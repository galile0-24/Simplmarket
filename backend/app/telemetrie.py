"""Télémétrie vers Application Insights (Azure Monitor) : requêtes HTTP, appels sortants, journaux et métriques.

Sans APPLICATIONINSIGHTS_CONNECTION_STRING (développement, tests), les métriques existent mais rien n'est envoyé.
"""
import os

from opentelemetry import metrics

# Le nom du service (api ou worker) vient de OTEL_SERVICE_NAME, posé par le chart Helm.
MESURES = metrics.get_meter("simplmarket")


def configurer() -> None:
    """À appeler une fois au démarrage du processus, avant de créer l'application FastAPI."""
    if not os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING"):
        return
    from azure.monitor.opentelemetry import configure_azure_monitor

    # Seuls les journaux de l'application (loggers « app.* ») sont envoyés, pas ceux des bibliothèques.
    configure_azure_monitor(logger_name="app", enable_live_metrics=True)
