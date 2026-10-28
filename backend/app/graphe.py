"""Le graphe LangGraph : superviseur -> un des six agents -> relecture.

Chaque nœud enregistre sa sortie en base dès qu'il a fini (callback « enregistrer »).
Si un worker meurt, le suivant relance le graphe avec les sorties déjà enregistrées :
les nœuds terminés renvoient leur sortie sans rappeler le modèle.
"""
from collections.abc import Awaitable, Callable
from typing import TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph

from .agents import AGENTS
from .generation import choisir_agent, executer_agent, relire


class Etat(TypedDict):
    demande: str
    contexte: str
    historique: str
    agent: str
    # Sorties des étapes déjà faites, par nom d'étape (superviseur, <agent>, relecture).
    sorties: dict[str, str]


# enregistrer(nom de l'étape, sortie, agent choisi ou None) : persiste l'étape en base.
Enregistreur = Callable[[str, str, str | None], Awaitable[None]]


def _enregistreur(config: RunnableConfig) -> Enregistreur:
    return config["configurable"]["enregistrer"]


async def superviseur(etat: Etat, config: RunnableConfig) -> dict:
    if "superviseur" in etat["sorties"]:
        return {}
    if etat["agent"] in AGENTS:
        cle, raison = etat["agent"], "Agent choisi par l'utilisateur."
    else:
        cle, raison = await choisir_agent(etat["demande"], etat["historique"])
    sortie = f"{AGENTS[cle].nom} — {raison}"
    await _enregistreur(config)("superviseur", sortie, cle)
    return {"agent": cle, "sorties": {**etat["sorties"], "superviseur": sortie}}


def noeud_agent(cle: str):
    async def agent(etat: Etat, config: RunnableConfig) -> dict:
        if cle in etat["sorties"]:
            return {}
        sortie = await executer_agent(cle, etat["demande"], etat["contexte"], etat["historique"])
        await _enregistreur(config)(cle, sortie, None)
        return {"sorties": {**etat["sorties"], cle: sortie}}

    return agent


async def relecture(etat: Etat, config: RunnableConfig) -> dict:
    if "relecture" in etat["sorties"]:
        return {}
    cle = etat["agent"]
    sortie = await relire(cle, etat["demande"], etat["contexte"], etat["sorties"][cle])
    await _enregistreur(config)("relecture", sortie, None)
    return {"sorties": {**etat["sorties"], "relecture": sortie}}


def construire() -> StateGraph:
    graphe = StateGraph(Etat)
    graphe.add_node("superviseur", superviseur)
    for cle in AGENTS:
        graphe.add_node(cle, noeud_agent(cle))
    graphe.add_node("relecture", relecture)

    graphe.add_edge(START, "superviseur")
    graphe.add_conditional_edges("superviseur", lambda etat: etat["agent"], list(AGENTS))
    for cle in AGENTS:
        graphe.add_edge(cle, "relecture")
    graphe.add_edge("relecture", END)
    return graphe


GRAPHE = construire().compile()
