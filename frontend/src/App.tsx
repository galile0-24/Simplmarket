import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, estActif } from "./api";
import Conversation from "./Conversation";
import ProfilMarque from "./ProfilMarque";
import Supervision from "./Supervision";
import { IconeAgent, Logo } from "./ui";

type Vue = { page: "chat"; conversation: string | null } | { page: "marque" } | { page: "supervision" };

export default function App() {
  const [vue, setVue] = useState<Vue>({ page: "chat", conversation: null });
  const [menuOuvert, setMenuOuvert] = useState(false);
  const client = useQueryClient();

  const info = useQuery({ queryKey: ["info"], queryFn: api.info });
  const conversations = useQuery({
    queryKey: ["conversations"],
    queryFn: api.conversations,
    refetchInterval: (r) => (r.state.data?.some((c) => estActif(c.statut)) ? 2000 : false),
  });
  const supprimer = useMutation({
    mutationFn: api.supprimerConversation,
    onSuccess: (_, id) => {
      if (vue.page === "chat" && vue.conversation === id) setVue({ page: "chat", conversation: null });
      client.invalidateQueries({ queryKey: ["conversations"] });
    },
  });

  const aller = (v: Vue) => {
    setVue(v);
    setMenuOuvert(false);
  };
  const conversationActive = vue.page === "chat" ? vue.conversation : null;

  return (
    <div className="flex h-dvh overflow-hidden">
      {menuOuvert && <div className="fixed inset-0 z-20 bg-black/20 md:hidden" onClick={() => setMenuOuvert(false)} />}
      <aside
        className={`fixed inset-y-0 left-0 z-30 flex w-72 flex-col border-r border-bordure bg-sable transition-transform md:static md:translate-x-0 ${
          menuOuvert ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex items-center gap-2 px-4 py-4">
          <Logo />
          <span className="font-semibold tracking-tight">Pilote Agence</span>
        </div>

        <div className="px-3">
          <button
            onClick={() => aller({ page: "chat", conversation: null })}
            className="flex w-full items-center gap-2 rounded-lg border border-bordure bg-white px-3 py-2 text-sm font-medium shadow-sm hover:border-accent"
          >
            <span className="text-lg leading-none text-accent">+</span> Nouvelle demande
          </button>
        </div>

        <nav className="mt-3 space-y-0.5 px-3 text-sm">
          <BoutonMenu actif={vue.page === "marque"} onClick={() => aller({ page: "marque" })}>
            Profil de marque
          </BoutonMenu>
          <BoutonMenu actif={vue.page === "supervision"} onClick={() => aller({ page: "supervision" })}>
            Supervision cloud
          </BoutonMenu>
        </nav>

        <p className="mt-5 px-6 text-xs font-medium uppercase tracking-wide text-gris">Conversations</p>
        <ul className="mt-1 flex-1 space-y-0.5 overflow-y-auto px-3 pb-3 text-sm">
          {conversations.data?.map((c) => (
            <li key={c.id} className="group relative">
              <button
                onClick={() => aller({ page: "chat", conversation: c.id })}
                className={`flex w-full items-center gap-2 rounded-lg px-3 py-2 pr-8 text-left ${
                  conversationActive === c.id ? "bg-white shadow-sm" : "hover:bg-white/60"
                }`}
              >
                <IconeAgent agent={c.agent} petite />
                <span className="truncate">{c.titre}</span>
                {estActif(c.statut) && <span className="ml-auto h-2 w-2 shrink-0 animate-pulse rounded-full bg-accent" />}
              </button>
              <button
                onClick={() => supprimer.mutate(c.id)}
                title="Supprimer la conversation"
                className="absolute top-1/2 right-2 hidden -translate-y-1/2 rounded px-1 text-gris hover:text-red-700 group-hover:block"
              >
                ×
              </button>
            </li>
          ))}
          {conversations.data?.length === 0 && <li className="px-3 py-2 text-gris">Aucune conversation.</li>}
        </ul>

        {info.data && (
          <div className="border-t border-bordure px-4 py-3 text-xs text-gris">
            API : <code className="font-mono">{info.data.pod}</code>
            <br />
            Génération : {info.data.generateur === "simule" ? "simulée (gratuite)" : info.data.modele}
          </div>
        )}
      </aside>

      <main className="flex min-w-0 flex-1 flex-col">
        <div className="flex items-center gap-2 border-b border-bordure px-4 py-3 md:hidden">
          <button onClick={() => setMenuOuvert(true)} className="rounded-md px-2 py-1 text-lg" aria-label="Menu">
            ☰
          </button>
          <Logo />
        </div>
        {vue.page === "chat" && (
          <Conversation
            key={vue.conversation ?? "nouvelle"}
            conversationId={vue.conversation}
            onCreee={(id) => setVue({ page: "chat", conversation: id })}
          />
        )}
        {vue.page === "marque" && <ProfilMarque />}
        {vue.page === "supervision" && <Supervision />}
      </main>
    </div>
  );
}

function BoutonMenu({ actif, onClick, children }: { actif: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      onClick={onClick}
      className={`w-full rounded-lg px-3 py-2 text-left ${actif ? "bg-white shadow-sm" : "hover:bg-white/60"}`}
    >
      {children}
    </button>
  );
}
