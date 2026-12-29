"""Build data/reference/reference.json.

1. Writes the curated demo collection. Every record starts as ILLUSTRATIVE — NOT VERIFIED
   with NO source identifier, version, licence or URL: nothing is filled from memory.
2. Unless --offline, asks UniProt, NCBI Gene and Reactome. Only values returned by those
   services are written, and only then is a record or relationship marked verified.
An unreachable service leaves the affected records illustrative; it never fails the build.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

from app import config

ILLUSTRATIVE = "ILLUSTRATIVE — NOT VERIFIED"
VERIFIED = "VERIFIED AGAINST SOURCE"
CURATED = "OVAHX curated demo list"

PATHWAYS = {  # slug: (name, description, conditions)
    "insulin-signalling": ("Signaling by Insulin receptor", "Cellular response to insulin binding its receptor.", ["T2DM"]),
    "insulin-secretion": ("Regulation of insulin secretion", "Control of insulin release by pancreatic beta cells.", ["T2DM"]),
    "glucose-metabolism": ("Glucose metabolism", "Breakdown and synthesis of glucose.", ["T2DM"]),
    "incretin": ("Incretin synthesis, secretion, and inactivation", "Gut hormones that amplify insulin release.", ["T2DM"]),
    "pi3k-akt": ("PI3K/AKT activation", "Kinase cascade downstream of growth and insulin signals.", ["T2DM"]),
    "beta-cell": ("Regulation of gene expression in beta cells", "Transcriptional programme of pancreatic beta cells.", ["T2DM"]),
    "renin-angiotensin": ("Metabolism of Angiotensinogen to Angiotensins", "Renin-angiotensin processing.", ["HTN", "CKD"]),
    "angiotensin-receptor": ("G alpha (q) signalling events", "Receptor signalling used by angiotensin II receptors.", ["HTN"]),
    "nitric-oxide": ("Metabolism of nitric oxide: NOS3 activation and regulation", "Nitric oxide production and vascular tone.", ["HTN"]),
    "kidney-development": ("Kidney development", "Formation of nephrons and the filtration barrier.", ["CKD"]),
    "slit-diaphragm": ("Nephrin family interactions", "Protein contacts of the glomerular filtration barrier.", ["CKD"]),
    "tgf-beta": ("Signaling by TGF-beta Receptor Complex", "Fibrosis-related signalling.", ["CKD"]),
    "inflammation": ("Interleukin-6 family signaling", "Inflammatory cytokine signalling.", ["T2DM", "CKD"]),
    "lipid": ("Plasma lipoprotein assembly, remodeling, and clearance", "Lipid transport in blood.", ["HTN"]),
    "oxidative-stress": ("KEAP1-NFE2L2 pathway", "Cellular response to oxidative stress.", ["CKD"]),
}

GENES = {  # symbol: (gene name, protein name, pathways, conditions)
    "INS": ("insulin", "Insulin", ["insulin-signalling", "insulin-secretion"], ["T2DM"]),
    "INSR": ("insulin receptor", "Insulin receptor", ["insulin-signalling"], ["T2DM"]),
    "IRS1": ("insulin receptor substrate 1", "Insulin receptor substrate 1", ["insulin-signalling", "pi3k-akt"], ["T2DM"]),
    "PIK3R1": ("PI3K regulatory subunit 1", "PI3-kinase regulatory subunit alpha", ["pi3k-akt", "insulin-signalling"], []),
    "AKT2": ("AKT serine/threonine kinase 2", "RAC-beta serine/threonine-protein kinase", ["pi3k-akt"], ["T2DM"]),
    "SLC2A4": ("solute carrier family 2 member 4", "Glucose transporter type 4", ["glucose-metabolism"], ["T2DM"]),
    "GCK": ("glucokinase", "Hexokinase-4", ["glucose-metabolism", "insulin-secretion"], ["T2DM"]),
    "TCF7L2": ("transcription factor 7 like 2", "Transcription factor 7-like 2", ["beta-cell"], ["T2DM"]),
    "PPARG": ("peroxisome proliferator activated receptor gamma", "PPAR-gamma", ["beta-cell", "lipid"], ["T2DM"]),
    "KCNJ11": ("potassium inwardly rectifying channel J11", "ATP-sensitive K+ channel Kir6.2", ["insulin-secretion"], ["T2DM"]),
    "ABCC8": ("ATP binding cassette subfamily C member 8", "Sulfonylurea receptor 1", ["insulin-secretion"], ["T2DM"]),
    "SLC30A8": ("solute carrier family 30 member 8", "Zinc transporter 8", ["insulin-secretion"], ["T2DM"]),
    "HNF1A": ("HNF1 homeobox A", "Hepatocyte nuclear factor 1-alpha", ["beta-cell"], ["T2DM"]),
    "SLC5A2": ("solute carrier family 5 member 2", "Sodium/glucose cotransporter 2", ["glucose-metabolism"], []),
    "GLP1R": ("glucagon like peptide 1 receptor", "GLP-1 receptor", ["incretin", "insulin-secretion"], ["T2DM"]),
    "AGT": ("angiotensinogen", "Angiotensinogen", ["renin-angiotensin"], ["HTN"]),
    "REN": ("renin", "Renin", ["renin-angiotensin"], ["HTN", "CKD"]),
    "ACE": ("angiotensin I converting enzyme", "Angiotensin-converting enzyme", ["renin-angiotensin"], ["HTN"]),
    "AGTR1": ("angiotensin II receptor type 1", "Type-1 angiotensin II receptor", ["angiotensin-receptor"], ["HTN"]),
    "NOS3": ("nitric oxide synthase 3", "Nitric oxide synthase, endothelial", ["nitric-oxide"], ["HTN"]),
    "UMOD": ("uromodulin", "Uromodulin", ["kidney-development"], ["CKD", "HTN"]),
    "APOL1": ("apolipoprotein L1", "Apolipoprotein L1", ["lipid"], ["CKD"]),
    "NPHS1": ("NPHS1 adhesion molecule, nephrin", "Nephrin", ["slit-diaphragm", "kidney-development"], ["CKD"]),
    "PKD1": ("polycystin 1", "Polycystin-1", ["kidney-development"], ["CKD"]),
    "TGFB1": ("transforming growth factor beta 1", "TGF-beta-1 proprotein", ["tgf-beta"], ["CKD"]),
    "SMAD3": ("SMAD family member 3", "Mothers against decapentaplegic homolog 3", ["tgf-beta"], ["CKD"]),
    "TNF": ("tumor necrosis factor", "Tumor necrosis factor", ["inflammation"], ["T2DM"]),
    "IL6": ("interleukin 6", "Interleukin-6", ["inflammation"], ["T2DM", "CKD"]),
    "APOE": ("apolipoprotein E", "Apolipoprotein E", ["lipid"], ["CKD"]),
    "NFE2L2": ("NFE2 like bZIP transcription factor 2", "Nuclear factor erythroid 2-related factor 2", ["oxidative-stress"], ["CKD"]),
}

# Matched against the NAME of a UniProt disease entry only. Descriptions are never searched:
# they contain negations ("lack of severe hypertension") and passing mentions.
CONDITION_TERMS = {"T2DM": r"type 2 diabetes mellitus|diabetes mellitus, non-insulin-dependent",
                   "HTN": r"\bessential hypertension\b",
                   "CKD": r"chronic kidney disease|\bkidney disease\b|glomerulosclerosis"}


def entity(eid, etype, name, description):
    return {"entity_id": eid, "entity_type": etype, "preferred_name": name, "description": description,
            "source_database": CURATED, "source_record_id": None, "source_version": None, "licence": None,
            "retrieval_date": None, "source_url": None, "verification_status": ILLUSTRATIVE}


def relation(source, target, rel_type):
    return {"source_id": source, "target_id": target, "rel_type": rel_type, "source_database": CURATED,
            "source_record_id": None, "evidence": None, "verification_status": ILLUSTRATIVE}


def curated():
    entities, relations = [], []
    for slug, (name, desc, conditions) in PATHWAYS.items():
        entities.append(entity(f"pathway:{slug}", "pathway", name, desc))
        relations += [relation(f"pathway:{slug}", f"condition:{c}", "ASSOCIATED_WITH") for c in conditions]
    for symbol, (gene_name, protein, pathways, conditions) in GENES.items():
        entities.append(entity(f"gene:{symbol}", "gene", symbol, f"Human gene: {gene_name}."))
        entities.append(entity(f"protein:{symbol}", "protein", protein, f"Protein product of {symbol}."))
        relations.append(relation(f"gene:{symbol}", f"protein:{symbol}", "ENCODES"))
        relations += [relation(f"gene:{symbol}", f"pathway:{p}", "ASSOCIATED_WITH") for p in pathways]
        relations += [relation(f"gene:{symbol}", f"condition:{c}", "PUBLISHED_RESEARCH_ASSOCIATION") for c in conditions]
    return {"entities": entities, "relationships": relations}


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "lifegraph-reference-loader", "Accept": "application/json"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read().decode(), resp.headers
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503) or attempt == 3:
                raise
            time.sleep(2 * (attempt + 1))


def verify(data):
    by_id = {e["entity_id"]: e for e in data["entities"]}
    rels = {(r["source_id"], r["target_id"], r["rel_type"]): r for r in data["relationships"]}
    today = date.today().isoformat()
    errors = []

    def mark(rec, database, record_id, evidence=None):
        rec.update(source_database=database, source_record_id=record_id, verification_status=VERIFIED)
        if "rel_type" in rec:
            rec["evidence"] = evidence

    def upgrade(eid, database, record_id, version, licence, url, name=None):
        e = by_id[eid]
        mark(e, database, record_id)
        e.update(source_version=version, licence=licence, source_url=url, retrieval_date=today)
        if name:
            e["preferred_name"] = name

    # UniProt: protein records, plus disease statements that support gene-condition associations.
    accessions = {}
    for symbol in GENES:
        try:
            q = urllib.parse.quote(f"gene_exact:{symbol} AND organism_id:9606 AND reviewed:true")
            body, headers = fetch(f"https://rest.uniprot.org/uniprotkb/search?query={q}&format=json&size=5")
            hits = [h for h in json.loads(body)["results"]
                    if h.get("genes", [{}])[0].get("geneName", {}).get("value") == symbol]
            if not hits:
                continue
            hit = hits[0]
            acc = hit["primaryAccession"]
            accessions[symbol] = acc
            release = headers.get("X-UniProt-Release")
            upgrade(f"protein:{symbol}", "UniProt", acc, release, "CC BY 4.0",
                    f"https://www.uniprot.org/uniprotkb/{acc}",
                    hit.get("proteinDescription", {}).get("recommendedName", {}).get("fullName", {}).get("value"))
            mark(rels[(f"gene:{symbol}", f"protein:{symbol}", "ENCODES")], "UniProt", acc)
            diseases = [c["disease"]["diseaseId"] for c in hit.get("comments", [])
                        if c.get("commentType") == "DISEASE" and c.get("disease", {}).get("diseaseId")]
            for cond, pattern in CONDITION_TERMS.items():
                key = (f"gene:{symbol}", f"condition:{cond}", "PUBLISHED_RESEARCH_ASSOCIATION")
                named = [d for d in diseases if re.search(pattern, d, re.I)]
                if key in rels and named:
                    mark(rels[key], "UniProt", acc, f"UniProt disease entry: {'; '.join(named)}")
        except Exception as exc:  # network or format problem: stay illustrative
            errors.append(f"UniProt {symbol}: {type(exc).__name__}")
            if not accessions:
                break

    # NCBI Gene: identifiers for the genes.
    ncbi_version = None
    for symbol in GENES:
        try:
            base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
            if ncbi_version is None:
                info, _ = fetch(f"{base}/einfo.fcgi?db=gene&retmode=json&tool=lifegraph")
                ncbi_version = "Entrez Gene updated " + json.loads(info)["einforesult"]["dbinfo"][0]["lastupdate"]
            body, _ = fetch(f"{base}/esearch.fcgi?db=gene&retmode=json&tool=lifegraph&term="
                            + urllib.parse.quote(f"{symbol}[sym] AND human[orgn] AND alive[prop]"))
            ids = json.loads(body)["esearchresult"]["idlist"]
            if ids:  # the symbol search also matches aliases, so require the official symbol
                time.sleep(0.4)
                body, _ = fetch(f"{base}/esummary.fcgi?db=gene&retmode=json&tool=lifegraph&id={','.join(ids)}")
                summaries = json.loads(body)["result"]
                ids = [i for i in ids if summaries[i].get("name") == symbol]
            if len(ids) == 1:
                upgrade(f"gene:{symbol}", "NCBI Gene", ids[0], ncbi_version,
                        "See NCBI usage policies (not checked)", f"https://www.ncbi.nlm.nih.gov/gene/{ids[0]}")
            time.sleep(0.4)  # NCBI asks for at most 3 requests per second
        except Exception as exc:
            errors.append(f"NCBI {symbol}: {type(exc).__name__}")
            if ncbi_version is None:
                break

    # Reactome: pathway records by exact name, then gene membership via the UniProt accession.
    try:
        base = "https://reactome.org/ContentService"
        version = "Reactome release " + fetch(f"{base}/data/database/version")[0].strip()
        stable = {}
        for slug, (name, _, _) in PATHWAYS.items():
            try:
                q = urllib.parse.urlencode({"query": name, "species": "Homo sapiens", "types": "Pathway"})
                body, _ = fetch(f"{base}/search/query?{q}")
                for group in json.loads(body).get("results", []):
                    for hit in group.get("entries", []):
                        if re.sub("<[^>]+>", "", hit.get("name", "")).strip().lower() == name.lower():
                            stable[slug] = hit["stId"]
            except Exception as exc:
                errors.append(f"Reactome {slug}: {type(exc).__name__}")
        for slug, st_id in stable.items():
            upgrade(f"pathway:{slug}", "Reactome", st_id, version, "Terms at https://reactome.org/license (not checked)",
                    f"https://reactome.org/content/detail/{st_id}")
        # Participants include those of all sub-pathways (the accession mapping lists only the lowest level).
        for slug, st_id in stable.items():
            try:
                body, _ = fetch(f"{base}/data/participants/{st_id}/referenceEntities")
            except Exception as exc:
                errors.append(f"Reactome participants {slug}: {type(exc).__name__}")
                continue
            member = {p.get("identifier") for p in json.loads(body) if p.get("databaseName") == "UniProt"}
            for symbol, acc in accessions.items():
                if acc in member and slug in GENES[symbol][2]:
                    mark(rels[(f"gene:{symbol}", f"pathway:{slug}", "ASSOCIATED_WITH")], "Reactome", st_id,
                         "Protein listed among the pathway's participants")
    except Exception as exc:
        errors.append(f"Reactome: {type(exc).__name__}")
    return errors


def write_doc(data):
    """docs/scientific-sources.md is generated, so it cannot disagree with the data the app loads."""
    ents, rels = data["entities"], data["relationships"]
    ok = lambda rows: sum(r["verification_status"] == VERIFIED for r in rows)
    cell = lambda v: str(v).replace("|", "/") if v else "—"
    lines = [
        "# Scientific sources", "",
        "Generated by `make reference` from `data/reference/reference.json`. Do not edit by hand.", "",
        f"- Entities: {len(ents)}, of which {ok(ents)} verified against a source and {len(ents) - ok(ents)} illustrative.",
        f"- Relationships: {len(rels)}, of which {ok(rels)} verified and {len(rels) - ok(rels)} illustrative.", "",
        "## Sources the loader queries", "",
        "| Source | Used for | Licence recorded when verified |", "|---|---|---|",
        "| UniProt REST | Protein records; disease statements for gene–condition links | CC BY 4.0 |",
        "| NCBI E-utilities (Gene) | Gene identifiers | Not checked: see NCBI usage policies |",
        "| Reactome Content Service | Pathway identifiers; gene–pathway membership | Not checked: see https://reactome.org/license |", "",
        "Only the UniProt licence text was read and confirmed. Check all terms before redistributing this data.", "",
        "## What the labels mean", "",
        f"- **{VERIFIED}**: identifier and provenance came from that service on the retrieval date shown.",
        "  Descriptions stay OVAHX's own summaries. A verified pathway record does not verify its link to a condition.",
        f"- **{ILLUSTRATIVE}**: part of the hand-curated demo list. No identifier, version, licence or URL is recorded.",
        "  Names and relationships reflect general background knowledge and have **not** been checked.", "",
        "Pathway–condition links are always illustrative: no service used here asserts them.",
        "A gene–condition link is verified only when the **name** of a UniProt disease entry for that gene names the",
        "condition. For chronic kidney disease this includes named kidney diseases, many of them rare single-gene",
        "forms, which is narrower than CKD in general. Read the evidence column before relying on a link.", "",
        "LOINC codes 4548-4, 2160-0 and 2345-7 are hard-coded in the mapping table and are **not** verified by this",
        "loader; check them against loinc.org before any real use. The same applies to the SNOMED CT and ICD-10 codes",
        "used to recognise the three conditions.", "",
        "## Records", "",
        "| Entity | Name | Source | Source id | Version | Retrieved | Status |", "|---|---|---|---|---|---|---|"]
    lines += [f"| {e['entity_id']} | {cell(e['preferred_name'])} | {cell(e['source_database'])} | {cell(e['source_record_id'])} "
              f"| {cell(e['source_version'])} | {cell(e['retrieval_date'])} | {e['verification_status']} |" for e in ents]
    lines += ["", "## Verified gene–condition links", "", "| Gene | Condition | Evidence |", "|---|---|---|"]
    lines += [f"| {r['source_id']} | {r['target_id']} | {cell(r['evidence'])} ({r['source_record_id']}) |" for r in rels
              if r["rel_type"] == "PUBLISHED_RESEARCH_ASSOCIATION" and r["verification_status"] == VERIFIED]
    (config.ROOT / "docs" / "scientific-sources.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(offline: bool = False):
    data = curated()
    errors = [] if offline else verify(data)
    path = config.REFERENCE / "reference.json"
    n_new = sum(e["verification_status"] == VERIFIED for e in data["entities"])
    if path.exists():  # never replace a better-verified file with a worse one
        old = json.loads(path.read_text(encoding="utf-8"))
        if sum(e["verification_status"] == VERIFIED for e in old["entities"]) > n_new:
            print("Keeping existing reference file (it has more verified records).")
            write_doc(old)
            return
    config.REFERENCE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    write_doc(data)
    n_rel = sum(r["verification_status"] == VERIFIED for r in data["relationships"])
    print(f"Reference: {len(data['entities'])} entities ({n_new} verified), "
          f"{len(data['relationships'])} relationships ({n_rel} verified).")
    if errors:
        print(f"{len(errors)} source requests failed, e.g. {errors[:3]}. Affected records stay {ILLUSTRATIVE}.", file=sys.stderr)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    main(ap.parse_args().offline)
