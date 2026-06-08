import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";

interface KeyboardHelpProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

const BINDINGS = [
  ["j / k", "Move selection down / up"],
  ["Enter", "Open selected item"],
  ["e", "Archive / handle (inbox)"],
  ["a / r", "Admit / reject (quarantine)"],
  ["/ or ⌘K", "Command palette"],
  ["g then i/a/l/g/s", "Go to Inbox / Ask / Library / Graph / Settings"],
  ["Esc", "Clear selection / close overlay"],
  ["?", "Keyboard help"],
];

export function KeyboardHelp({ open, onOpenChange }: KeyboardHelpProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Keyboard shortcuts</DialogTitle>
        </DialogHeader>
        <dl className="space-y-2">
          {BINDINGS.map(([key, desc]) => (
            <div key={key} className="flex justify-between gap-4 text-body">
              <dt className="font-mono text-small">{key}</dt>
              <dd className="text-muted-foreground">{desc}</dd>
            </div>
          ))}
        </dl>
      </DialogContent>
    </Dialog>
  );
}
