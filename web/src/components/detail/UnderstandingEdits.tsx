import { useRef, useState } from "react";
import { categoryLabel } from "@/lib/understandingLabels";
import { useCorrectUnderstanding } from "@/data/hooks";
import type { CorrectionOperation, DocumentUnderstanding, ExtractedObject } from "@/data/types";


const fieldLabel = (value: string) => value.replaceAll("_", " ").replace(/^./, c => c.toUpperCase());
const button = "rounded-lg border border-outline-variant px-3 py-2 text-body-sm disabled:opacity-50";
type Values = ExtractedObject["values"];
type Draft = { key: string; id?: string; values: Values };

function Source({ data }: { data: DocumentUnderstanding }) {
  return <details className="order-first min-w-0 rounded-lg bg-surface-container p-3 lg:order-last lg:sticky lg:top-2 lg:self-start" open>
    <summary className="cursor-pointer font-medium">Original content</summary>
    <div className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap break-words text-body-sm">
      <p className="font-semibold">{data.source?.title}</p>
      {Object.entries(data.source?.structured ?? {}).map(([key, value]) => <p key={key}>{fieldLabel(key)}: {String(value ?? "")}</p>)}
      {data.source?.parts.map(part => <p className="mt-3" key={part.id}>{part.text}</p>)}
    </div>
  </details>;
}

export function UnderstandingEdits({ data, documentId }: { data: DocumentUnderstanding; documentId: string }) {
  if (!data.interpretation_id) return null;
  return <SavedEdits data={data} documentId={documentId} />;
}

function SavedEdits({ data, documentId }: { data: DocumentUnderstanding; documentId: string }) {
  const [editor, setEditor] = useState<string | null>(null);
  const save = useCorrectUnderstanding(documentId);
  const close = () => { setEditor(null); save.reset(); };
  const activeEdits = data.edits?.filter(edit => !edit.undo_id && !edit.undone) ?? [];
  return <section aria-label="Edit analysis" className="space-y-3">
    <div className="flex flex-wrap gap-3">
      <button className={button} disabled={editor !== null} onClick={() => setEditor("@categories")}>Edit categories</button>
      {(data.classes ?? []).filter(spec => spec.fields.length && data.report?.selected_classes?.includes(spec.id)).map(spec =>
        <button key={spec.id} className={button} disabled={editor !== null} onClick={() => setEditor(spec.id)}>Edit {categoryLabel(spec.id).toLowerCase()} details</button>)}
      {data.report?.entities && <button className={button} disabled={editor !== null} onClick={() => setEditor("@names")}>Edit names</button>}
    </div>
    {!!data.needs_review?.length && <p>Some saved edits belong to an older version of this content. Review them before applying them again.</p>}
    {!!data.new_analysis_available?.length && <p>Your saved {data.new_analysis_available.map(categoryLabel).join(", ")} details are shown. A new analysis is available under Model results.</p>}
    {editor && <Editor key={`${documentId}:${editor}`} data={data} documentId={documentId} group={editor} close={close} />}
    {!!activeEdits.length && <details><summary className="cursor-pointer text-body-sm">Your edits ({activeEdits.length})</summary>
      <ul className="mt-3 space-y-3">{activeEdits.toReversed().map(edit => <li key={edit.id} className="flex flex-wrap items-center gap-3 text-body-sm">
        <span>{edit.classes.map(categoryLabel).join(", ")} · {new Date(edit.created_at).toLocaleString()}</span>
        {!!edit.changes?.length && <details className="w-full"><summary className="cursor-pointer">View edit</summary>{edit.changes.map((change, index) => <div key={index} className="mt-2 grid min-w-0 gap-3 sm:grid-cols-2">
          <div className="min-w-0"><p className="font-semibold">Before</p><SavedValues values={change.original ?? { categories: "Previous selection" }} /></div>
          <div className="min-w-0"><p className="font-semibold">{change.kind === "remove" ? "Removed" : "Saved"}</p>{change.kind !== "remove" && <SavedValues values={change.values} />}</div>
        </div>)}</details>}
        <button className={button} disabled={save.isPending || editor !== null} onClick={() => save.mutate({ interpretation_id: data.interpretation_id!, correction_version: data.correction_version!, idempotency_key: crypto.randomUUID(), undo_id: edit.id })}>Undo edit</button>
      </li>)}</ul></details>}
    {save.isError && <p role="alert">{save.error.message || "This edit could not be undone. Reload and try again."}</p>}
  </section>;
}

function Editor({ data, documentId, group, close }: { data: DocumentUnderstanding; documentId: string; group: string; close: () => void }) {
  const save = useCorrectUnderstanding(documentId);
  const [base] = useState({ id: data.interpretation_id!, version: data.correction_version! });
  const [categories, setCategories] = useState(() => Object.fromEntries((data.classes ?? []).map(spec => [spec.id, data.report?.selected_classes?.includes(spec.id) ?? false])));
  const spec = data.classes?.find(spec => spec.id === group);
  const [originals] = useState(() => group === "@names" ? (data.report?.entities?.mentions ?? []).map(row => ({ key: row.object_id!, id: row.object_id, values: { name: row.name, type: row.type, role: row.role } as Values })) :
    (data.report?.extraction?.[group]?.objects ?? []).map(row => ({ key: row.object_id!, id: row.object_id, values: Object.fromEntries([...(spec?.fields ?? []), ...(spec?.children ? [spec.children] : [])].map(field => [field, structuredClone(row.values[field])])) })));
  const [rows, setRows] = useState<Draft[]>(() => structuredClone(originals));
  const retryKey = useRef<{ payload: string; id: string } | null>(null);
  const update = (key: string, field: string, value: Values[string]) => setRows(rows => rows.map(row => row.key === key ? { ...row, values: { ...row.values, [field]: value } } : row));
  const blank = (): Values => group === "@names" ? { name: null, type: "organization", role: null } : Object.fromEntries([...(spec?.fields ?? []).map(field => [field, null]), ...(spec?.children ? [[spec.children, []]] : [])]);
  const add = (values = blank()) => setRows(rows => [...rows, { key: crypto.randomUUID(), values }]);
  const submit = (extract = false) => {
    const operations: CorrectionOperation[] = group === "@categories" ? [{ kind: "categories", class_id: group, values: Object.fromEntries(Object.entries(categories).filter(([key, value]) => value !== (data.report?.selected_classes?.includes(key) ?? false))) }] : [
      ...originals.filter(row => !rows.some(draft => draft.id === row.id)).map(row => ({ kind: "remove" as const, class_id: group, target_id: row.id })),
      ...rows.filter(row => !row.id || JSON.stringify(row.values) !== JSON.stringify(originals.find(original => original.id === row.id)?.values)).map(row => ({ kind: row.id ? "set" as const : "add" as const, class_id: group, target_id: row.id, values: row.id && group !== "@names" ? Object.fromEntries(Object.entries(row.values).filter(([key, value]) => JSON.stringify(value) !== JSON.stringify(originals.find(original => original.id === row.id)?.values[key]))) : row.values })),
    ];
    if (!operations.length) { close(); return; }
    const payload = JSON.stringify({ operations, extract });
    if (retryKey.current?.payload !== payload) retryKey.current = { payload, id: crypto.randomUUID() };
    save.mutate({ interpretation_id: base.id, correction_version: base.version, idempotency_key: retryKey.current.id, operations, extract_added: extract }, { onSuccess: close });
  };
  const addedExtractable = data.classes?.some(item => item.fields.length && categories[item.id] && !data.report?.selected_classes?.includes(item.id));
  const moveChild = (from: string, index: number, target: string) => setRows(current => {
    if (!spec?.children) return current;
    const child = (current.find(row => row.key === from)!.values[spec.children] as Record<string, string | null>[])[index];
    const result = current.map(row => {
      if (row.key === from) return { ...row, values: { ...row.values, [spec.children!]: (row.values[spec.children!] as Record<string, string | null>[]).filter((_, i) => i !== index) } };
      if (row.key === target) return { ...row, values: { ...row.values, [spec.children!]: [...row.values[spec.children!] as Record<string, string | null>[], child] } };
      return row;
    });
    if (target === "@split") result.push({ key: crypto.randomUUID(), values: { ...blank(), [spec.children]: [child] } });
    return result;
  });
  return <div role="dialog" aria-label={`Edit ${categoryLabel(group)}`} className="space-y-4 rounded-xl border border-outline-variant p-4">
    <h4 className="font-semibold">{group === "@categories" ? "Edit categories" : `Edit ${categoryLabel(group).toLowerCase()}`}</h4>
    <div className="grid min-w-0 gap-4 lg:grid-cols-2"><div className="order-last min-w-0 space-y-4 lg:order-first">
      {group === "@categories" ? <fieldset className="space-y-3"><legend className="mb-3 text-body-sm">Choose all that apply, or leave all unchecked.</legend>{data.classes?.map(item => <label key={item.id} className="flex gap-3"><input type="checkbox" checked={categories[item.id]} onChange={event => setCategories({ ...categories, [item.id]: event.target.checked })} />{categoryLabel(item.id)}</label>)}</fieldset> : <>
        {rows.map((row, index) => <fieldset key={row.key} className="min-w-0 space-y-3 rounded-lg border border-outline-variant p-3">
          <legend className="px-1">{group === "@names" ? "Name" : "Item"} {index + 1}</legend>
          {(group === "@names" ? ["name", "type", "role"] : spec?.fields ?? []).map(field => <label key={field} className="block text-body-sm">{fieldLabel(field)}
            {group === "@names" && field !== "name" ? <select aria-label={`${fieldLabel(field)} ${index + 1}`} className="mt-1 block w-full rounded border border-outline-variant bg-surface p-2" value={String(row.values[field] ?? "")} onChange={event => update(row.key, field, event.target.value || null)}>
              {field === "role" && <option value="">Not specified</option>}
              {(field === "type" ? ["person", "organization", "project", "product", "location", "event"] : ["named_subject", "merchant", "provider", "traveler", "purchaser", "sender", "recipient", "author", "publisher", "other"]).map(value => <option key={value} value={value}>{fieldLabel(value)}</option>)}
            </select> : <input aria-label={`${fieldLabel(field)} ${index + 1}`} className="mt-1 block w-full min-w-0 rounded border border-outline-variant bg-surface p-2" value={String(row.values[field] ?? "")} onChange={event => update(row.key, field, event.target.value || null)} placeholder="Not specified" />}
          </label>)}
          {spec?.children && <div className="space-y-3"><p>{fieldLabel(spec.children)}</p>{(row.values[spec.children] as Record<string, string | null>[] ?? []).map((child, childIndex) => <fieldset key={childIndex} className="space-y-2 border-l-2 border-outline-variant pl-3"><legend>Entry {childIndex + 1}</legend>
            {spec.child_fields.map(field => <label key={field} className="block text-body-sm">{fieldLabel(field)}<input aria-label={`${fieldLabel(field)} ${index + 1}.${childIndex + 1}`} className="mt-1 block w-full min-w-0 rounded border border-outline-variant bg-surface p-2" value={child[field] ?? ""} onChange={event => update(row.key, spec.children!, (row.values[spec.children!] as Record<string, string | null>[]).map((entry, i) => i === childIndex ? { ...entry, [field]: event.target.value || null } : entry))} /></label>)}
            <div className="flex flex-wrap gap-3"><button className={button} onClick={() => update(row.key, spec.children!, (row.values[spec.children!] as Record<string, string | null>[]).filter((_, i) => i !== childIndex))}>Remove entry</button>
              <select aria-label={`Move entry ${index + 1}.${childIndex + 1}`} className={button} value="" onChange={event => moveChild(row.key, childIndex, event.target.value)}><option value="">Move entry…</option>{rows.filter(target => target.key !== row.key).map(target => <option key={target.key} value={target.key}>To item {rows.indexOf(target) + 1}</option>)}<option value="@split">Split into a new item</option></select></div>
          </fieldset>)}<button className={button} onClick={() => update(row.key, spec.children!, [...row.values[spec.children!] as Record<string, string | null>[], Object.fromEntries(spec.child_fields.map(field => [field, null]))])}>Add entry</button></div>}
          <button className={button} onClick={() => setRows(rows => rows.filter(item => item.key !== row.key))}>Remove {group === "@names" ? "name" : "item"}</button>
        </fieldset>)}
        <button className={button} onClick={() => add()}>Add {group === "@names" ? "name" : "item"}</button>
      </>}
    </div><Source data={data} /></div>
    {save.isError && <div role="alert" className="space-y-2"><p>{save.error.message || "Your edit could not be saved. Your draft is still here."}</p><p>Copy any changes you want to keep before closing this editor and reopening the latest version.</p></div>}
    <div className="sticky bottom-0 flex flex-wrap gap-3 bg-surface py-3"><button className={button} disabled={save.isPending} onClick={() => submit()}>{save.isPending ? "Saving…" : "Save changes"}</button>
      {group === "@categories" && addedExtractable && <button className={button} disabled={save.isPending || ["queued", "running"].includes(data.status)} onClick={() => submit(true)}>Save and extract details</button>}
      <button className={button} disabled={save.isPending} onClick={close}>Cancel</button>
    </div>
  </div>;
}

function SavedValues({ values }: { values: Record<string, unknown> }) {
  return <dl className="space-y-1">{Object.entries(values).filter(([key]) => !["object_id", "source_key", "support", "origin", "field_origins", "evidence", "source_span"].includes(key)).map(([key, value]) => <div key={key} className="break-words"><dt>{fieldLabel(key)}</dt><dd>{value === null ? "Not specified" : typeof value === "object" ? JSON.stringify(value) : typeof value === "boolean" ? value ? "Selected" : "Not selected" : String(value)}</dd></div>)}</dl>;
}
