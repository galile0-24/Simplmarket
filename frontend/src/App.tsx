import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, estActif } from "./api";
import Conversation from "./Conversation";
import ProfilMarque from "./ProfilMarque";
import Supervision from "./Supervision";
import { IconeAgent, Logo, boutonPrincipal } from "./ui";

type Onglet = "chat" | "marque" | "supervision";

const ONGLETS: { cle: Onglet; libelle: string }[] = [
  { cle: "chat", libelle: "Agents" },
  { cle: "marque", libelle: "Profil de marque" },
  { cle: "supervision", libelle: "Supervision" },
];

export default function App() {
  const [onglet, setOnglet] = useState<Onglet>("chat");
  const [conversation, setConversation] = useState<string | null>(null);
  const [menuOuvert, setMenuOuvert] = useState(false);
  const info = useQuery({ queryKey: ["info"], queryFn: api.info });

  return (
    <div className="flex h-dvh flex-col">
      <header className="border-b border-bordure bg-fond">
        <div className="flex h-14 items-center gap-3 px-4 sm:px-6">
          <Logo />
          <span className="text-bordure-forte">/</span>
          <span className="text-sm font-medium">Simplmarket</span>
          {info.data && (
            <span className="rounded-full border border-bordure px-2 py-0.5 text-xs text-doux">
              {info.data.generateur === "simule" ? "Simulé" : info.data.modele}
            </span>
          )}
          {info.data && (
            <span className="ml-auto hidden font-mono text-xs text-doux sm:inline">api · {info.data.pod}</span>
          )}
        </div>
        <nav className="-mb-px flex gap-1 overflow-x-auto px-2 sm:px-4">
          {ONGLETS.map((o) => (
            <button
              key={o.cle}
              onClick={() => setOnglet(o.cle)}
              className={`relative px-3 pt-1 pb-3 text-sm whitespace-nowrap transition-colors ${
                onglet === o.cle ? "text-texte" : "text-doux hover:text-texte"
              }`}
            >
              {o.libelle}
              {onglet === o.cle && <span className="absolute inset-x-2 bottom-0 h-0.5 rounded-full bg-texte" />}
            </button>
          ))}
        </nav>
      </header>

      <div className="flex min-h-0 flex-1">
        {onglet === "chat" && (
          <>
            {menuOuvert && (
              <div className="fixed inset-0 z-20 bg-black/30 md:hidden" onClick={() => setMenuOuvert(false)} />
            )}
            <ListeConversations
              active={conversation}
              ouverte={menuOuvert}
              onChoisir={(id) => {
                setConversation(id);
                setMenuOuvert(false);
              }}
            />
            <main className="flex min-w-0 flex-1 flex-col">
              <button
                onClick={() => setMenuOuvert(true)}
                className="border-b border-bordure px-4 py-2 text-left text-sm text-doux md:hidden"
              >
                ☰ Conversations
              </button>
              <Conversation key={conversation ?? "nouvelle"} conversationId={conversation} onCreee={setConversation} />
            </main>
          </>
        )}
        {onglet === "marque" && <ProfilMarque />}
        {onglet === "supervision" && <Supervision />}
      </div>
    </div>
  );
}

function ListeConversations({
  active,
  ouverte,
  onChoisir,
}: {
  active: string | null;
  ouverte: boolean;
  onChoisir: (id: string | null) => void;
}) {
  const client = useQueryClient();
  const conversations = useQuery({
    queryKey: ["conversations"],
    queryFn: api.conversations,
    refetchInterval: (r) => (r.state.data?.some((c) => estActif(c.statut)) ? 2000 : false),
  });
  const supprimer = useMutation({
    mutationFn: api.supprimerConversation,
    onSuccess: (_, id) => {
      if (active === id) onChoisir(null);
      client.invalidateQueries({ queryKey: ["conversations"] });
    },
  });

  return (
    <aside
      className={`fixed inset-y-0 left-0 z-30 flex w-64 flex-col border-r border-bordure bg-fond-doux transition-transform md:static md:translate-x-0 ${
        ouverte ? "translate-x-0" : "-translate-x-full"
      }`}
    >
      <div className="p-3">
        <button onClick={() => onChoisir(null)} className={`${boutonPrincipal} w-full`}>
          Nouvelle demande
        </button>
      </div>
      <p className="px-4 pt-2 pb-1 text-xs text-doux">Conversations</p>
      <ul className="flex-1 space-y-px overflow-y-auto px-2 pb-3 text-sm">
        {conversations.data?.map((c) => (
          <li key={c.id} className="group relative">
            <button
              onClick={() => onChoisir(c.id)}
              className={`flex w-full items-center gap-2 rounded-md px-2 py-1.5 pr-7 text-left ${
                active === c.id ? "bg-fond-survol text-texte" : "text-doux hover:bg-fond-survol hover:text-texte"
              }`}
            >
              <IconeAgent agent={c.agent} petite />
              <span className="truncate">{c.titre}</span>
              {estActif(c.statut) && <span className="ml-auto h-2 w-2 shrink-0 animate-pulse rounded-full bg-attente" />}
            </button>
            <button
              onClick={() => supprimer.mutate(c.id)}
              title="Supprimer la conversation"
              className="absolute top-1/2 right-1.5 hidden h-5 w-5 -translate-y-1/2 rounded text-doux group-hover:block hover:bg-bordure hover:text-texte"
            >
              ×
            </button>
          </li>
        ))}
        {conversations.data?.length === 0 && <li className="px-2 py-1.5 text-doux">Aucune conversation.</li>}
      </ul>
    </aside>
  );
}
