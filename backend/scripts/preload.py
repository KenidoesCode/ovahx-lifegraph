"""Import the synthetic sample dataset once, so a hosted demo starts with data."""
from app import config
from app.services import pipeline
from app.services.ingestion import readers

if __name__ == "__main__":
    uploads = [pipeline.Upload(n, readers.SUPPORTED_EXTENSIONS[n[n.rfind("."):]], (config.GENERATED / n).read_bytes())
               for n in config.SAMPLE_FILES]
    pipeline.start("sample", uploads, background=False)
