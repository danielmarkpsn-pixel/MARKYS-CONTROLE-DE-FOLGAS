"""Run only after backup and verification of legacy record ownership."""
import argparse
import os
from dotenv import load_dotenv

def main():
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirm-single-unit", action="store_true")
    args = parser.parse_args()
    if not args.confirm_single_unit:
        parser.error("Confirme que todos os dados antigos pertencem à unidade original e que existe backup.")
    name = os.environ.get("MARKYS_UNIT_NAME", "").strip()
    owner = os.environ.get("ADMIN_USERNAME", "").strip()
    if not name or not owner or not os.environ.get("DATABASE_URL", "").startswith("postgresql+psycopg://"):
        parser.error("Configure MARKYS_UNIT_NAME, ADMIN_USERNAME e DATABASE_URL PostgreSQL.")
    from backend.database import Base, engine
    import backend.models
    from backend.multiunit_schema import migrate_verified_single_unit
    Base.metadata.create_all(engine)
    unit = migrate_verified_single_unit(engine, name, owner)
    print(f"Migração concluída. Unidade original: {unit}")

if __name__ == "__main__":
    main()
