"use client";

import { useEffect, useState } from "react";

import type { Me } from "@/lib/types";

import { NavLinks } from "./Sidebar";
import { Icon } from "./ui";

/** Menu sur petit écran (la barre latérale n'apparaît qu'à partir de 1024 px) : bouton et panneau glissant. */
export function MobileNav({ me, alerts = 0 }: { me: Me; alerts?: number }) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [open]);

  return (
    <div className="lg:hidden print:hidden">
      <button
        onClick={() => setOpen(true)}
        aria-label="Ouvrir le menu"
        aria-expanded={open}
        className="relative grid h-9 w-9 place-items-center rounded-full bg-side text-lime"
      >
        <Icon name="menu" className="h-5 w-5" />
        {alerts > 0 && <i className="absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full border-2 border-surface bg-[#f26b3a]" />}
      </button>
      {open && (
        <div className="fixed inset-0 z-50 flex" role="dialog" aria-modal="true" aria-label="Menu">
          <button className="absolute inset-0 bg-black/30" aria-label="Fermer le menu" onClick={() => setOpen(false)} />
          <aside className="relative flex h-full w-[260px] max-w-[85vw] flex-col overflow-y-auto bg-surface px-3 py-4 shadow-xl">
            <div className="mb-4 flex items-center justify-between px-1">
              <span className="flex items-center gap-2.5 text-[17px] font-bold">
                <span className="grid h-[34px] w-[34px] place-items-center rounded-[10px] bg-side text-lime">
                  <Icon name="logo" className="h-5 w-5" />
                </span>
                Baromètre
              </span>
              <button onClick={() => setOpen(false)} aria-label="Fermer le menu" className="grid h-8 w-8 place-items-center rounded-full hover:bg-surface-2">
                <Icon name="close" className="h-5 w-5" />
              </button>
            </div>
            <NavLinks me={me} alerts={alerts} onNavigate={() => setOpen(false)} />
          </aside>
        </div>
      )}
    </div>
  );
}
