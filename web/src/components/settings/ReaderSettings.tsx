import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { useReaderPreferences } from "@/hooks/useReaderPreferences";
import {
  DEFAULT_READER_PREFERENCES,
  type ReaderFontSize,
  type ReaderPreferences,
  type ReaderSpacing,
  type ReaderTextWidth,
} from "@/reader/readerPreferences";

interface ReaderChoice<Value extends string> {
  value: Value;
  label: string;
  description: string;
}

interface ReaderPreferenceGroup<Key extends keyof ReaderPreferences> {
  key: Key;
  legend: string;
  choices: readonly ReaderChoice<ReaderPreferences[Key]>[];
}

const FONT_SIZE_CHOICES: readonly ReaderChoice<ReaderFontSize>[] = [
  { value: "small", label: "Small", description: "More text on each line" },
  { value: "standard", label: "Standard", description: "Matches Hermione’s default" },
  { value: "large", label: "Large", description: "Larger article text" },
];

const TEXT_WIDTH_CHOICES: readonly ReaderChoice<ReaderTextWidth>[] = [
  { value: "narrow", label: "Narrow", description: "Shorter lines" },
  { value: "standard", label: "Standard", description: "Balanced line length" },
  { value: "wide", label: "Wide", description: "Uses more pane width" },
];

const SPACING_CHOICES: readonly ReaderChoice<ReaderSpacing>[] = [
  { value: "compact", label: "Compact", description: "Tighter prose rhythm" },
  { value: "comfortable", label: "Comfortable", description: "Matches Hermione’s default" },
  { value: "relaxed", label: "Relaxed", description: "More breathing room" },
];

const GROUPS: readonly ReaderPreferenceGroup<keyof ReaderPreferences>[] = [
  { key: "fontSize", legend: "Font size", choices: FONT_SIZE_CHOICES },
  { key: "textWidth", legend: "Text width", choices: TEXT_WIDTH_CHOICES },
  { key: "spacing", legend: "Spacing", choices: SPACING_CHOICES },
];

export function ReaderSettings() {
  const { preferences, setPreference, reset } = useReaderPreferences();
  const isDefault =
    preferences.fontSize === DEFAULT_READER_PREFERENCES.fontSize &&
    preferences.textWidth === DEFAULT_READER_PREFERENCES.textWidth &&
    preferences.spacing === DEFAULT_READER_PREFERENCES.spacing;

  return (
    <section aria-labelledby="reader-settings-heading" className="space-y-5 border-t border-outline-variant pt-6">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 id="reader-settings-heading" className="text-heading font-semibold">
            Reader
          </h2>
          <p className="text-small text-muted-foreground">
            Tune long-form article text without changing the rest of the interface.
          </p>
        </div>
        <Button
          type="button"
          size="sm"
          variant="outline"
          aria-label="Reset reader settings"
          onClick={reset}
          disabled={isDefault}
        >
          Reset reader settings
        </Button>
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        {GROUPS.map((group) => (
          <fieldset key={group.key} className="min-w-0">
            <legend className="mb-2 text-body-dense font-semibold text-on-surface">
              {group.legend}
            </legend>
            <div className="space-y-2">
              {group.choices.map((choice) => {
                const id = `reader-${group.key.replace(/[A-Z]/g, (letter) => `-${letter.toLowerCase()}`)}-${choice.value}`;
                const selected = preferences[group.key] === choice.value;
                return (
                  <label key={choice.value} htmlFor={id} className="block cursor-pointer">
                    <input
                      id={id}
                      type="radio"
                      name={`reader-${group.key}`}
                      value={choice.value}
                      checked={selected}
                      onChange={() => setPreference(group.key, choice.value)}
                      className="peer sr-only"
                    />
                    <span className="flex min-h-11 items-center gap-3 rounded-lg border border-outline-variant bg-surface-container-low px-3 py-2 transition-colors hover:border-outline peer-checked:border-primary peer-checked:bg-surface-container peer-focus-visible:ring-2 peer-focus-visible:ring-ring/40 peer-focus-visible:ring-offset-2 peer-focus-visible:ring-offset-background">
                      <span className="min-w-0 flex-1">
                        <span className="block text-body-dense font-semibold text-on-surface">
                          {choice.label}
                        </span>
                        <span className="block text-small text-muted-foreground">
                          {choice.description}
                        </span>
                      </span>
                      {selected ? (
                        <span className="flex shrink-0 items-center gap-1 text-micro font-semibold text-primary">
                          <Icon name="check_circle" className="text-sm" />
                          Selected
                        </span>
                      ) : null}
                    </span>
                  </label>
                );
              })}
            </div>
          </fieldset>
        ))}
      </div>
    </section>
  );
}
