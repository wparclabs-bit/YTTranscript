import { useEffect, useState } from "react";
import { FilePlus2, FolderOpen, Sparkles, Trash2, X } from "lucide-react";
import { getBridge } from "../lib/bridge";
import type { Config, Preset, TranscriptItem } from "../lib/types";
import { AiModelSwitcher } from "../components/AiModelSwitcher";
import { Badge, Button, SectionHeading, Select, Toggle } from "../components/ui";

type ManualSummarizeProps = {
  presets: Preset[];
  config: Config;
  onConfigChanged: (config: Config) => void;
  onOpenAiSettings: () => void;
  onPresetsChanged: (presets: Preset[]) => void;
  onJobStarted: () => void;
  onToast: (message: string) => void;
};

export function ManualSummarize({
  presets,
  config,
  onConfigChanged,
  onOpenAiSettings,
  onPresetsChanged,
  onJobStarted,
  onToast,
}: ManualSummarizeProps) {
  const bridge = getBridge();
  const [paths, setPaths] = useState<string[]>([]);
  const [transcripts, setTranscripts] = useState<TranscriptItem[]>([]);
  const [presetId, setPresetId] = useState(presets[0]?.id ?? "exhaustive");
  const [promptText, setPromptText] = useState(presets[0]?.system_prompt ?? "");
  const [dirty, setDirty] = useState(false);
  const [overwrite, setOverwrite] = useState(false);
  const [exportPdf, setExportPdf] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);

  const preset = presets.find((item) => item.id === presetId) ?? presets[0];

  useEffect(() => {
    if (!preset) return;
    setPromptText(preset.system_prompt);
    setDirty(false);
  }, [presetId, preset?.system_prompt]);

  useEffect(() => {
    let cancelled = false;
    bridge.discover_transcripts_from_paths(paths).then((result) => {
      if (cancelled) return;
      if (result.ok && result.data) setTranscripts(result.data.transcripts);
    });
    return () => {
      cancelled = true;
    };
  }, [bridge, paths]);

  const addPaths = (incoming: string[]) => {
    setPaths((current) => Array.from(new Set([...current, ...incoming])));
  };

  const pickFiles = async () => {
    const result = await bridge.pick_transcript_files();
    if (result.ok && result.data?.paths) addPaths(result.data.paths);
  };

  const pickFolder = async () => {
    const result = await bridge.pick_transcript_folder();
    if (result.ok && result.data?.path) addPaths([result.data.path]);
  };

  const removePath = (path: string) => {
    setPaths((current) => current.filter((item) => item !== path));
  };

  const savePrompt = async () => {
    if (!preset) return;
    setBusy("save");
    const result = await bridge.save_preset(presetId, promptText, preset.name, preset.file_tag);
    setBusy(null);
    if (result.ok && result.data) {
      onPresetsChanged(result.data.presets);
      setDirty(false);
      onToast("Prompt saved");
    } else {
      onToast(result.error ?? "Could not save the prompt");
    }
  };

  const resetPrompt = async () => {
    const result = await bridge.reset_preset(presetId);
    if (result.ok && result.data) {
      onPresetsChanged(result.data.presets);
      const restored = result.data.preset;
      if (restored) setPromptText(restored.system_prompt);
      setDirty(false);
      onToast("Prompt reset to default");
    } else {
      onToast(result.error ?? "Could not reset the prompt");
    }
  };

  const generate = async () => {
    const selected = transcripts.length ? transcripts.map((item) => item.path) : paths;
    if (!selected.length) {
      onToast("Select transcript files or a folder first");
      return;
    }
    setBusy("run");
    const result = await bridge.start_summary_batch(
      selected,
      presetId,
      dirty ? promptText : null,
      overwrite,
      exportPdf,
    );
    setBusy(null);
    if (result.ok) onJobStarted();
    else onToast(result.error ?? "Could not start the summary batch");
  };

  return (
    <div className="mx-auto w-full max-w-[980px] px-8 py-8">
      <SectionHeading
        title="Manual Summarize"
        description="Summarize existing transcripts from any channel or folder, including legacy v1.0 Markdown files. Edits to the prompt are used immediately even if you do not save them."
        action={
          <Badge tone="accent" className="whitespace-nowrap">
            {transcripts.length} transcript(s) selected
          </Badge>
        }
      />

      <div className="rounded-xl border border-subtle bg-surface p-4">
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" icon={<FilePlus2 className="h-3.5 w-3.5" />} onClick={pickFiles}>
            Select File(s)
          </Button>
          <Button size="sm" icon={<FolderOpen className="h-3.5 w-3.5" />} onClick={pickFolder}>
            Select Folder
          </Button>
          {paths.length ? (
            <Button
              size="sm"
              variant="ghost"
              icon={<Trash2 className="h-3.5 w-3.5" />}
              onClick={() => setPaths([])}
            >
              Clear selection
            </Button>
          ) : null}
        </div>
        <div className="mt-3 max-h-[226px] space-y-1 overflow-y-auto rounded-lg border border-subtle bg-input p-2">
          {transcripts.length === 0 ? (
            <div className="px-2 py-6 text-center text-[12px] text-muted">
              No transcripts selected. Pick files or a folder to discover Markdown transcripts.
            </div>
          ) : (
            transcripts.map((item) => (
              <div
                key={item.path}
                className="flex items-center gap-2 rounded-md px-2 py-1.5 text-[12px] hover:bg-hover"
              >
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-ink">{item.title}</span>
                  <span className="block truncate text-[10.5px] text-muted">
                    {item.channel} · {item.date} · {item.path}
                  </span>
                </span>
                <button
                  aria-label="Remove"
                  onClick={() => removePath(item.path)}
                  className="rounded p-1 text-muted hover:bg-hover hover:text-danger"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            ))
          )}
        </div>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-[1.4fr_1fr]">
        <div className="rounded-xl border border-subtle bg-surface p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-[13px] font-semibold text-ink">System prompt</h3>
            <div className="flex items-center gap-2">
              {preset?.customized || dirty ? <Badge tone="warning">Customized</Badge> : <Badge>Built-in</Badge>}
              <div className="w-[190px]">
                <Select value={presetId} onChange={setPresetId}>
                  {presets.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name}
                    </option>
                  ))}
                </Select>
              </div>
            </div>
          </div>
          <textarea
            value={promptText}
            onChange={(event) => {
              setPromptText(event.target.value);
              setDirty(true);
            }}
            className="mt-3 h-[210px] w-full resize-none rounded-lg border border-subtle bg-input px-3 py-2 font-mono text-[11.5px] leading-relaxed text-ink focus:border-accent focus:outline-none"
            spellCheck={false}
          />
          <div className="mt-2 flex items-center gap-2">
            <Button size="sm" busy={busy === "save"} onClick={savePrompt}>
              Save Prompt
            </Button>
            <Button size="sm" variant="ghost" onClick={resetPrompt}>
              Reset Default
            </Button>
            <span className="ml-auto text-[11px] text-muted">
              {dirty ? "Unsaved edits will still be used on Generate." : "Matches the saved preset."}
            </span>
          </div>
        </div>

        <div className="flex flex-col justify-between rounded-xl border border-subtle bg-surface p-4">
          <div>
            <h3 className="text-[13px] font-semibold text-ink">Options</h3>
            <div className="mt-3 space-y-3">
              <AiModelSwitcher
                config={config}
                onConfigChanged={onConfigChanged}
                onOpenSettings={onOpenAiSettings}
                onToast={onToast}
              />
              <Toggle
                checked={overwrite}
                onChange={setOverwrite}
                label="Overwrite existing"
                hint="Off skips an existing summary with the same preset tag."
              />
              <Toggle
                checked={exportPdf}
                onChange={setExportPdf}
                label="Also export PDF"
                hint="One-click PyMuPDF export with Mermaid cards."
              />
            </div>
            <div className="mt-4 rounded-lg border border-subtle bg-input px-3 py-2 text-[11.5px] leading-relaxed text-muted">
              Language is always preserved from the transcript. Map-Reduce runs automatically for long files; failures are isolated to
              one warning per file.
            </div>
          </div>
          <Button
            variant="primary"
            size="lg"
            className="mt-4 w-full"
            icon={<Sparkles className="h-4 w-4" />}
            busy={busy === "run"}
            onClick={generate}
          >
            Generate Summary
          </Button>
        </div>
      </div>
    </div>
  );
}
