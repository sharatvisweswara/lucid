import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { KEYBOARD_HELP_SECTIONS } from "@/lib/keyboardShortcuts";

interface KeyboardHelpProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function KeyboardHelp({ open, onOpenChange }: KeyboardHelpProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Keyboard shortcuts</DialogTitle>
        </DialogHeader>
        <div className="space-y-5">
          {KEYBOARD_HELP_SECTIONS.map((section) => (
            <section key={section.title} className="space-y-2">
              <h3 className="font-label text-micro font-bold uppercase tracking-[0.2em] text-outline">
                {section.title}
              </h3>
              <dl className="space-y-2">
                {section.items.map((item) => (
                  <div key={item.id} className="flex justify-between gap-4 text-body">
                    <dt className="font-mono text-small">{item.label}</dt>
                    <dd className="text-right text-muted-foreground">{item.description}</dd>
                  </div>
                ))}
              </dl>
            </section>
          ))}
        </div>
      </DialogContent>
    </Dialog>
  );
}
