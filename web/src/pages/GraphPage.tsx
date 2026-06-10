import { Link } from "@tanstack/react-router";
import { Icon } from "@/components/ui/icon";
import { AppShell } from "@/components/shell/AppShell";
import { Button } from "@/components/ui/button";

export function GraphPage() {
  return (
    <AppShell title="Graph" detailMode="library" showDetail={false} layout="standard">
      <div className="flex flex-1 flex-col items-center justify-center gap-4 p-8 text-center">
        <Icon name="hub" className="text-5xl text-muted-foreground" />
        <div>
          <p className="text-heading font-semibold">Visual graph coming later</p>
          <p className="mt-1 text-body text-muted-foreground">
            Entity pages are available now for exploration.
          </p>
        </div>
        <Button asChild variant="outline">
          <Link to="/entities">Browse entities</Link>
        </Button>
      </div>
    </AppShell>
  );
}
