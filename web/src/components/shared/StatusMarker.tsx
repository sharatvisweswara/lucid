import { Icon } from "@/components/ui/icon";
import { Badge } from "@/components/ui/badge";
import type { DocumentStatus } from "@/data/types";

export function StatusMarker({ status }: { status: DocumentStatus }) {
  if (status === "ready") return null;

  if (status === "processing") {
    return (
      <Badge variant="processing" className="gap-1">
        <Icon name="progress_activity" className="text-xs animate-spin motion-reduce:animate-none" />
        Processing
      </Badge>
    );
  }

  if (status === "failed") {
    return <Badge variant="failed">Failed</Badge>;
  }

  return <Badge variant="default">Queued</Badge>;
}
