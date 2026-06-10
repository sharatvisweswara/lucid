import { useState } from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { Icon } from "@/components/ui/icon";
import { AddDocumentsSection } from "./command-center/AddDocumentsSection";
import { DataStreamsSection } from "./command-center/DataStreamsSection";
import { QuickNoteSection } from "./command-center/QuickNoteSection";
import { cn } from "@/lib/utils";

type Tab = "note" | "documents" | "streams";

const TABS: { value: Tab; label: string; icon: string }[] = [
  { value: "note", label: "Note", icon: "edit_note" },
  { value: "documents", label: "Documents", icon: "link" },
  { value: "streams", label: "Streams", icon: "cable" },
];

interface CommandCenterProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function CommandCenter({ open, onOpenChange }: CommandCenterProps) {
  const [tab, setTab] = useState<Tab>("note");
  // Brief confirmation shown after a successful ingest; the drawer stays open
  // for repeated capture.
  const [confirmation, setConfirmation] = useState<string | null>(null);

  const onIngested = (message: string) => {
    setConfirmation(message);
    window.setTimeout(() => setConfirmation((current) => (current === message ? null : current)), 2500);
  };

  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal forceMount>
        <DialogPrimitive.Overlay
          inert={!open}
          className={cn(
            "fixed inset-0 z-[90] bg-on-background/40 backdrop-blur-sm transition-opacity duration-300",
            open ? "opacity-100" : "pointer-events-none opacity-0",
          )}
        />
        <DialogPrimitive.Content
          forceMount
          inert={!open}
          onOpenAutoFocus={(e) => e.preventDefault()}
          aria-describedby={undefined}
          className={cn(
            "fixed right-0 top-0 z-[100] flex h-full w-[min(480px,100vw)] flex-col border-l border-outline-variant/30 bg-surface-container-high shadow-raised transition-transform duration-300 ease-in-out",
            open ? "translate-x-0" : "translate-x-full",
          )}
        >
          <div className="paper-texture pointer-events-none absolute inset-0" aria-hidden />
          <div className="relative z-10 flex h-full flex-col p-gutter">
            <header className="mb-6 flex items-start justify-between">
              <div>
                <DialogPrimitive.Title className="font-display text-headline-md font-semibold text-secondary">
                  Command Center
                </DialogPrimitive.Title>
                <p className="font-label text-caption uppercase tracking-widest text-on-surface-variant opacity-70">
                  Add &amp; Configure
                </p>
              </div>
              <DialogPrimitive.Close className="flex h-9 w-9 items-center justify-center rounded-full text-on-surface-variant transition-colors hover:bg-surface-container-high hover:text-on-surface">
                <Icon name="close" className="text-xl" />
                <span className="sr-only">Close</span>
              </DialogPrimitive.Close>
            </header>

            <nav className="mb-5 flex gap-1 rounded-lg bg-surface-container p-1">
              {TABS.map((item) => (
                <button
                  key={item.value}
                  type="button"
                  onClick={() => setTab(item.value)}
                  className={cn(
                    "inline-flex flex-1 items-center justify-center gap-1.5 rounded-md px-3 py-1.5 font-label text-caption font-bold transition-colors",
                    tab === item.value
                      ? "bg-surface-container-lowest text-primary shadow-sm"
                      : "text-on-surface-variant hover:bg-surface-container-high",
                  )}
                >
                  <Icon name={item.icon} className="text-base" />
                  {item.label}
                </button>
              ))}
            </nav>

            <div className="min-h-0 flex-1 overflow-y-auto pr-1">
              {tab === "note" && <QuickNoteSection onIngested={() => onIngested("Note saved.")} />}
              {tab === "documents" && (
                <AddDocumentsSection onIngested={() => onIngested("Sent to the inbox.")} />
              )}
              {tab === "streams" && (
                <DataStreamsSection onIngested={() => onIngested("Stream added.")} />
              )}
            </div>

            <footer className="mt-4 flex h-6 items-center justify-end">
              {confirmation && (
                <span className="font-label text-caption text-status-ready">{confirmation}</span>
              )}
            </footer>
          </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
