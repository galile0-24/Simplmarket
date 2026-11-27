"""Réglages communs aux tests : la configuration exige DATABASE_URL (aucune base n'est contactée par défaut)."""
import os

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test@localhost/test")
