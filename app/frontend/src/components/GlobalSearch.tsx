"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { apiGet } from "@/lib/api";

import { Avatar, Icon } from "./ui";

interface Results {
  q: string;
  projects: { id: number; name: string; subtitle: string }[];
  tasks: { id: number; title: string; project_id: number; subtitle: string }[];
  people: { id: number; name: string; initials: string; subtitle: string }[];
}
type Hit = { key: string; group: string; label: string; subtitle: string; href: string; icon?: string; person?: { name: string; initials: string } };

/** Recherche de la barre du haut : projets, tâches et personnes, au clavier (↑ ↓ Entrée Échap, Ctrl+K pour ouvrir). */
export function GlobalSearch() {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const [q, setQ] = useState("");
  const [res, setRes] = useState<Results | null>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);

  // Recherche dès 2 caractères, après une courte pause de frappe.
  useEffect(() => {
    if (q.trim().length < 2) return;
    const controller = new AbortController();
    const t = setTimeout(() => {
      apiGet<Results>(`/search/?q=${encodeURIComponent(q.trim())}`, controller.signal)
        .then((r) => {
          setRes(r);
          setActive(0);
        })
        .catch(() => undefined);
    }, 180);
    return () => {
      clearTimeout(t);
      controller.abort();
    };
  }, [q]);

  // Ctrl+K (ou ⌘K) place le curseur dans la recherche ; un clic ailleurs ferme les résultats.
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        input.current?.focus();
        setOpen(true);
      }
    };
    const click = (e: MouseEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("keydown", key);
    document.addEventListener("mousedown", click);
    return () => {
      document.removeEventListener("keydown", key);
      document.removeEventListener("mousedown", click);
    };
  }, []);

  const shown = q.trim().length >= 2 ? res : null;
  const hits: Hit[] = shown
    ? [
        ...shown.projects.map((p) => ({ key: `p${p.id}`, group: "Projets", label: p.name, subtitle: p.subtitle, href: `/projets/${p.id}`, icon: "folder" })),
        ...shown.tasks.map((t) => ({ key: `t${t.id}`, group: "Tâches", label: t.title, subtitle: t.subtitle, href: `/projets/${t.project_id}`, icon: "taskalt" })),
        ...shown.people.map((u) => ({ key: `u${u.id}`, group: "Personnes", label: u.name, subtitle: u.subtitle, href: `/equipes#personne-${u.id}`, person: u })),
      ]
    : [];

  function go(hit: Hit | undefined) {
    if (!hit) return;
    setOpen(false);
    setQ("");
    router.push(hit.href);
  }

  return (
    <div ref={box} className="relative min-w-0 flex-1 sm:min-w-[200px]">
      <label className="flex h-9 items-center gap-2 rounded-full bg-surface-2 pl-3.5 pr-2 text-[12.5px] text-muted focus-within:ring-2 focus-within:ring-ink/15">
        <Icon name="search" />
        <span className="sr-only">Rechercher</span>
        <input
          ref={input}
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setActive((a) => Math.min(a + 1, hits.length - 1));
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setActive((a) => Math.max(a - 1, 0));
            } else if (e.key === "Enter") {
              e.preventDefault();
              go(hits[active]);
            } else if (e.key === "Escape") {
              setOpen(false);
              input.current?.blur();
            }
          }}
          role="combobox"
          aria-expanded={open && hits.length > 0}
          aria-controls="recherche-resultats"
          aria-autocomplete="list"
          className="min-w-0 flex-1 bg-transparent text-ink outline-none placeholder:text-muted"
          placeholder="Rechercher un projet, une tâche, une personne…"
        />
        <kbd className="hidden rounded-md bg-surface px-1.5 py-0.5 text-[10.5px] font-semibold text-muted sm:block">Ctrl K</kbd>
      </label>

      {open && q.trim().length >= 2 && (
        <div
          id="recherche-resultats"
          role="listbox"
          className="absolute left-0 right-0 top-[calc(100%+6px)] z-40 max-h-[420px] overflow-y-auto rounded-[18px] border border-line bg-surface p-2 shadow-[0_16px_36px_-14px_rgba(28,29,34,0.28)] [scrollbar-width:none]"
        >
          {!shown && <p className="px-3 py-2 text-[12.5px] text-muted">Recherche…</p>}
          {shown && hits.length === 0 && <p className="px-3 py-2 text-[12.5px] text-muted">Aucun résultat pour « {q.trim()} ».</p>}
          {hits.map((h, i) => (
            <div key={h.key}>
              {(i === 0 || hits[i - 1].group !== h.group) && <p className="px-3 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-wide text-muted">{h.group}</p>}
              <button
                type="button"
                role="option"
                aria-selected={i === active}
                onMouseEnter={() => setActive(i)}
                onClick={() => go(h)}
                className={`flex w-full items-center gap-2.5 rounded-[12px] px-3 py-2 text-left ${i === active ? "bg-surface-2" : ""}`}
              >
                {h.person ? (
                  <Avatar initials={h.person.initials} seed={h.person.name} size="h-7 w-7 text-[9.5px]" />
                ) : (
                  <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-surface-2 text-ink-2">
                    <Icon name={h.icon!} className="h-4 w-4" />
                  </span>
                )}
                <span className="min-w-0">
                  <b className="block truncate text-[12.5px] font-semibold text-ink">{h.label}</b>
                  {h.subtitle && <small className="block truncate text-[11px] text-muted">{h.subtitle}</small>}
                </span>
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
