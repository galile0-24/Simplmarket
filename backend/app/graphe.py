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
    # Modèle de chaque joueur (agents, « auto », « relecture ») : claude, deepseek, gemini, openai ; absent : claude.
    titulaires: dict[str, str]
    # Sorties des étapes déjà faites, par nom d'étape (superviseur, <agent>, relecture).
    sorties: dict[str, str]


# enregistrer(nom de l'étape, sortie, agent choisi ou None, fournisseur qui a joué) : persiste l'étape en base.
Enregistreur = Callable[[str, str, str | None, str], Awaitable[None]]


def _enregistreur(config: RunnableConfig) -> Enregistreur:
    return config["configurable"]["enregistrer"]


async def superviseur(etat: Etat, config: RunnableConfig) -> dict:
    if "superviseur" in etat["sorties"]:
        return {}
    if etat["agent"] in AGENTS:
        cle, raison, fournisseur = etat["agent"], "Agent choisi par l'utilisateur.", "claude"
    else:
        cle, raison, fournisseur = await choisir_agent(
            etat["demande"], etat["historique"], etat["titulaires"].get("auto", "claude")
        )
    sortie = f"{AGENTS[cle].nom} — {raison}"
    await _enregistreur(config)("superviseur", sortie, cle, fournisseur)
    return {"agent": cle, "sorties": {**etat["sorties"], "superviseur": sortie}}


def noeud_agent(cle: str):
    async def agent(etat: Etat, config: RunnableConfig) -> dict:
        if cle in etat["sorties"]:
            return {}
        # Mesures réelles propres au poste (PageSpeed et Search Console pour le SEO), fournies par le worker.
        collecter = config["configurable"].get("donnees")
        donnees = await collecter(cle, etat["demande"], etat["contexte"]) if collecter else ""
        sortie, fournisseur = await executer_agent(
            cle, etat["demande"], etat["contexte"], etat["historique"], etat["titulaires"].get(cle, "claude"), donnees
        )
        await _enregistreur(config)(cle, sortie, None, fournisseur)
        return {"sorties": {**etat["sorties"], cle: sortie}}

    return agent


async def relecture(etat: Etat, config: RunnableConfig) -> dict:
    if "relecture" in etat["sorties"]:
        return {}
    cle = etat["agent"]
    sortie, fournisseur = await relire(
        cle, etat["demande"], etat["contexte"], etat["sorties"][cle], etat["titulaires"].get("relecture", "claude")
    )
    await _enregistreur(config)("relecture", sortie, None, fournisseur)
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
