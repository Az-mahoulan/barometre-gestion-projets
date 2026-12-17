"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";

import { apiDelete, apiPatch, apiPost } from "@/lib/api";
import type { CalendarMonth, WeekItem } from "@/lib/types";

import { Icon } from "./ui";

const input = "field h-9 border-line bg-surface text-[13px]";

/** Fenêtre de saisie d'une réunion (création ou modification), avec projet et participants ; annulation possible. */
export function MeetingDialog({
  data,
  meeting,
  day,
  open,
  onClose,
  say,
}: {
  data: CalendarMonth;
  meeting: WeekItem | null;
  day: string;
  open: boolean;
  onClose: (saved: boolean) => void;
  say: (m: string) => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [f, setF] = useState({ title: "", kind: "meeting", date: day, time: "09:00", project: "", participants: [] as number[] });
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [openedFor, setOpenedFor] = useState<string | null>(null);

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  // À chaque ouverture, le formulaire reprend la réunion choisie (ou le jour sélectionné).
  const key = open ? `${meeting?.event_id ?? "new"}-${day}` : null;
  if (key !== openedFor) {
    setOpenedFor(key);
    setConfirming(false);
    setF(
      meeting
        ? {
            title: meeting.title,
            kind: meeting.subtitle === "Mission" ? "mission" : "meeting",
            date: meeting.date ?? day,
            time: meeting.time ?? "09:00",
            project: meeting.project_id ? String(meeting.project_id) : "",
            participants: meeting.participant_ids ?? [],
          }
        : { title: "", kind: "meeting", date: day, time: "09:00", project: "", participants: [] },
    );
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const body = { title: f.title, kind: f.kind, date: f.date, time: f.time, project: f.project ? Number(f.project) : null, participants: f.participants };
      if (meeting?.event_id) await apiPatch(`/events/${meeting.event_id}/`, body);
      else await apiPost("/events/", body);
      say(meeting ? `« ${f.title} » modifiée.` : `« ${f.title} » planifiée.`);
      onClose(true);
    } catch (err) {
      say((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function remove() {
    if (!meeting?.event_id) return;
    setBusy(true);
    try {
      await apiDelete(`/events/${meeting.event_id}/`);
      say(`« ${meeting.title} » annulée.`);
      onClose(true);
    } catch (err) {
      say((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const toggle = (id: number) => setF({ ...f, participants: f.participants.includes(id) ? f.participants.filter((x) => x !== id) : [...f.participants, id] });

  return (
    <dialog
      ref={ref}
      onCancel={() => onClose(false)}
      onClick={(e) => e.target === ref.current && onClose(false)}
      className="m-auto w-[min(560px,94vw)] rounded-2xl border border-line p-0 shadow-xl backdrop:bg-black/30"
    >
      <form onSubmit={submit} className="flex flex-col gap-3 p-6">
        <h2 className="text-base font-semibold">{meeting ? "Modifier la réunion" : "Nouvelle réunion"}</h2>
        <label className="flex flex-col gap-1 text-[11.5px] font-semibold text-muted">
          Intitulé *
          <input required maxLength={160} className={input} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="Ex. Point d’étape avec l’équipe terrain" />
        </label>
        <div className="grid gap-3 sm:grid-cols-3">
          <label className="flex flex-col gap-1 text-[11.5px] font-semibold text-muted">
            Type
            <select className={input} value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
              <option value="meeting">Réunion</option>
              <option value="mission">Mission</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 text-[11.5px] font-semibold text-muted">
            Jour *
            <input required type="date" className={input} value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} />
          </label>
          <label className="flex flex-col gap-1 text-[11.5px] font-semibold text-muted">
            Heure *
            <input required type="time" className={input} value={f.time} onChange={(e) => setF({ ...f, time: e.target.value })} />
          </label>
        </div>
        <label className="flex flex-col gap-1 text-[11.5px] font-semibold text-muted">
          Projet
          <select className={input} value={f.project} onChange={(e) => setF({ ...f, project: e.target.value })}>
            <option value="">— Réunion générale —</option>
            {data.projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        <fieldset>
          <legend className="text-[11.5px] font-semibold text-muted">Participants ({f.participants.length})</legend>
          <div className="mt-1.5 flex max-h-[132px] flex-wrap gap-1.5 overflow-y-auto">
            {data.people.map((u) => {
              const on = f.participants.includes(u.id);
              return (
                <button
                  type="button"
                  key={u.id}
                  aria-pressed={on}
                  onClick={() => toggle(u.id)}
                  className={`rounded-full px-2.5 py-1 text-[11.5px] font-semibold ${on ? "bg-side text-white" : "bg-surface-2 text-ink-2 hover:text-ink"}`}
                >
                  {on && "✓ "}
                  {u.name}
                </button>
              );
            })}
          </div>
        </fieldset>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <button className="btn btn-dark btn-sm" disabled={busy}>
            {meeting ? "Enregistrer" : "Planifier"}
          </button>
          <button type="button" className="btn btn-sm" onClick={() => onClose(false)}>
            Fermer
          </button>
          {meeting &&
            (confirming ? (
              <span className="ml-auto flex items-center gap-2 text-[12px] text-late">
                Annuler cette réunion ?
                <button type="button" className="btn btn-sm text-late" disabled={busy} onClick={remove}>
                  Oui, l’annuler
                </button>
              </span>
            ) : (
              <button type="button" className="ml-auto inline-flex items-center gap-1 text-[12px] font-semibold text-muted hover:text-late" onClick={() => setConfirming(true)}>
                <Icon name="trash" className="h-4 w-4" />
                Annuler la réunion
              </button>
            ))}
        </div>
      </form>
    </dialog>
  );
}
