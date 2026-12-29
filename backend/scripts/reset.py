"""`make reset`: regenerate the deterministic synthetic files and empty the application database."""
import argparse

from app import config
from app.services.reset import reset_database
from scripts.generate_data import generate

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--new-key", action="store_true", help="also rotate the pseudonymisation key")
    args = ap.parse_args()
    print("Synthetic data:", generate())
    if args.new_key:
        config.KEY_PATH.unlink(missing_ok=True)
    reset_database()
    print("Database reset. Reference data reloaded. Pseudonym key", "rotated." if args.new_key else "kept.")
