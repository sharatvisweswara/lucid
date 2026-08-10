import { DocumentRow } from "@/components/shared/DocumentRow";
import type { InboxItem } from "@/data/types";

interface InboxRowProps {
  item: InboxItem;
  selected: boolean;
  marked?: boolean;
  onClick: (event: { shiftKey: boolean }) => void;
  showClassifier?: boolean;
}

export function InboxRow({ item, selected, marked, onClick, showClassifier }: InboxRowProps) {
  return (
    <DocumentRow
      document={item.document}
      selected={selected}
      marked={marked}
      onClick={onClick}
      triage_labels={item.triage_labels}
      archived_at={item.archived_at}
      snippet={item.snippet}
      classifier_score={item.classifier_score}
      decided_by_rule={item.decided_by_rule}
      showClassifier={showClassifier}
    />
  );
}
