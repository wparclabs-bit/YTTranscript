import { useState, type Dispatch, type SetStateAction } from "react";
import {
  Bot,
  CheckCircle2,
  Cpu,
  Database,
  Download,
  KeyRound,
  MessageSquareText,
  Mic,
  Moon,
  Pin,
  Plus,
  RefreshCw,
  Share2,
  Sun,
  Trash2,
  Wrench,
  X,
} from "lucide-react";
import { getBridge } from "../../lib/bridge";
import type { Config, NotionParentType } from "../../lib/types";
import { Badge, Button, Select, Toggle, inputClass } from "../../components/ui";

type ExportsSectionProps = {
  draft: Config;
  setDraft: Dispatch<SetStateAction<Config>>;
  applyConfig: (next: Config) => void;
  onToast: (message: string) => void;
};

export function ExportsSection({ draft, setDraft, applyConfig, onToast }: ExportsSectionProps) {
  const bridge = getBridge();
  const [notionTokenInput, setNotionTokenInput] = useState("");
  const [enteringNotionToken, setEnteringNotionToken] = useState(false);
  const [notionClearConfirm, setNotionClearConfirm] = useState(false);
  const [notionConnection, setNotionConnection] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const browseObsidianVault = async () => {
    const result = await bridge.pick_obsidian_vault_dir();
    if (result.ok && result.data?.path) {
      setDraft((current) => ({ ...current, obsidian_vault_dir: result.data?.path ?? "" }));
    } else if (!result.ok) {
      onToast(result.error ?? "Could not pick a vault folder");
    }
  };

  const saveNotionToken = async () => {
    if (!notionTokenInput.trim()) return;
    setBusy("notion-token");
    const result = await bridge.set_notion_token(notionTokenInput);
    setNotionTokenInput("");
    setEnteringNotionToken(false);
    setBusy(null);
    if (result.ok && result.data) {
      const preserved = {
        obsidian_vault_dir: draft.obsidian_vault_dir,
        obsidian_subfolder: draft.obsidian_subfolder,
        obsidian_auto_export: draft.obsidian_auto_export,
        notion_parent_id: draft.notion_parent_id,
        notion_parent_type: draft.notion_parent_type,
        notion_auto_export: draft.notion_auto_export,
      };
      applyConfig(result.data.config);
      // Keep any not-yet-saved Exports edits in the draft (token already saved).
      setDraft((current) => ({ ...current, ...preserved }));
      onToast("Notion token saved securely");
    } else {
      onToast(result.error ?? "Could not save Notion token");
    }
  };

  const clearNotionToken = async () => {
    if (!notionClearConfirm) {
      setNotionClearConfirm(true);
      return;
    }
    setBusy("notion-token");
    const result = await bridge.clear_notion_token();
    setBusy(null);
    setNotionClearConfirm(false);
    if (result.ok && result.data) {
      const preserved = {
        obsidian_vault_dir: draft.obsidian_vault_dir,
        obsidian_subfolder: draft.obsidian_subfolder,
        obsidian_auto_export: draft.obsidian_auto_export,
        notion_parent_id: draft.notion_parent_id,
        notion_parent_type: draft.notion_parent_type,
        notion_auto_export: draft.notion_auto_export,
      };
      applyConfig(result.data.config);
      setDraft((current) => ({ ...current, ...preserved }));
      onToast("Notion token cleared");
    } else {
      onToast(result.error ?? "Could not clear Notion token");
    }
  };

  const testNotionConnection = async () => {
    setBusy("notion-test");
    setNotionConnection("Testing Notion connection…");
    const result = await bridge.test_notion_connection({
      notion_parent_id: draft.notion_parent_id,
      notion_parent_type: draft.notion_parent_type,
      transient_notion_token: notionTokenInput.trim() || undefined,
    });
    setBusy(null);
    if (result.ok && result.data) {
      setNotionConnection(`${result.data.ok ? "✓" : "×"} ${result.data.message}`);
    } else {
      setNotionConnection(`× ${result.error ?? "Notion connection test failed"}`);
    }
  };

  return (
              <div className="space-y-4">
                <div>
                  <h3 className="text-[14px] font-semibold text-ink">Exports</h3>
                  <p className="mt-1 text-[12px] text-muted">
                    Send finished summaries to Obsidian or Notion. Export settings save with
                    Save Settings; the Notion token saves immediately and securely on its own.
                  </p>
                </div>

                <div className="space-y-3 rounded-lg border border-subtle bg-input p-3">
                  <div>
                    <div className="text-[12px] font-medium text-secondary">Obsidian Vault</div>
                    <p className="mt-0.5 text-[11px] leading-relaxed text-muted">
                      One Markdown note per summary with YAML frontmatter; referenced images are
                      copied into the subfolder&apos;s <span className="font-mono">assets</span> folder.
                    </p>
                  </div>
                  <label className="block">
                    <span className="mb-1 block text-[12px] font-medium text-secondary">Vault folder</span>
                    <div className="flex gap-2">
                      <input
                        className={`${inputClass} font-mono`}
                        value={draft.obsidian_vault_dir}
                        onChange={(event) =>
                          setDraft((current) => ({ ...current, obsidian_vault_dir: event.target.value }))
                        }
                        placeholder="Pick your Obsidian vault folder"
                      />
                      <Button size="sm" className="whitespace-nowrap" onClick={() => void browseObsidianVault()}>
                        Browse
                      </Button>
                    </div>
                  </label>
                  <label className="block">
                    <span className="mb-1 block text-[12px] font-medium text-secondary">Subfolder inside the vault</span>
                    <input
                      className={`${inputClass} font-mono max-w-[260px]`}
                      value={draft.obsidian_subfolder}
                      onChange={(event) =>
                        setDraft((current) => ({ ...current, obsidian_subfolder: event.target.value }))
                      }
                      placeholder="YTTranscript"
                    />
                  </label>
                  <Toggle
                    checked={draft.obsidian_auto_export}
                    onChange={(value) =>
                      setDraft((current) => ({ ...current, obsidian_auto_export: value }))
                    }
                    label="Auto-export summaries to Obsidian"
                    hint="Runs after each successful summary; a vault problem warns without failing the summary."
                  />
                </div>

                <div className="space-y-3 rounded-lg border border-subtle bg-input p-3">
                  <div>
                    <div className="text-[12px] font-medium text-secondary">Notion</div>
                    <p className="mt-0.5 text-[11px] leading-relaxed text-muted">
                      Creates a page under a shared parent Page or Database. Give the integration
                      access to that parent in Notion first.
                    </p>
                  </div>
                  <div className="grid grid-cols-[1fr_170px] gap-3">
                    <label className="block">
                      <span className="mb-1 block text-[12px] font-medium text-secondary">Parent ID</span>
                      <input
                        className={`${inputClass} font-mono`}
                        value={draft.notion_parent_id}
                        onChange={(event) =>
                          setDraft((current) => ({ ...current, notion_parent_id: event.target.value }))
                        }
                        placeholder="Page or Database ID (or paste its URL)"
                      />
                    </label>
                    <label className="block">
                      <span className="mb-1 block text-[12px] font-medium text-secondary">Parent type</span>
                      <Select
                        aria-label="Parent type"
                        value={draft.notion_parent_type}
                        onChange={(value) =>
                          setDraft((current) => ({
                            ...current,
                            notion_parent_type: value as NotionParentType,
                          }))
                        }
                        options={[
                          { value: "page", label: "Page" },
                          { value: "database", label: "Database" },
                        ]}
                      />
                    </label>
                  </div>

                  <div className="space-y-2">
                    <span className="block text-[12px] font-medium text-secondary">Integration Token</span>
                    {draft.notion_token_status === "locked_other_pc" ? (
                      <div className="rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-[12px] leading-relaxed text-warning">
                        This token was encrypted for another Windows PC/user (DPAPI), so it cannot
                        be read here. Paste it again to re-activate it.
                      </div>
                    ) : null}
                    {enteringNotionToken || draft.notion_token_status !== "configured" ? (
                      <div className="flex gap-2">
                        <input
                          className={inputClass}
                          type="password"
                          autoComplete="off"
                          value={notionTokenInput}
                          onChange={(event) => setNotionTokenInput(event.target.value)}
                          placeholder="Paste Notion integration token…"
                        />
                        <Button
                          size="sm"
                          busy={busy === "notion-token"}
                          disabled={!notionTokenInput.trim()}
                          icon={<KeyRound className="h-3.5 w-3.5" />}
                          onClick={() => void saveNotionToken()}
                        >
                          Save Token
                        </Button>
                        {enteringNotionToken && draft.notion_token_status === "configured" ? (
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                              setEnteringNotionToken(false);
                              setNotionTokenInput("");
                            }}
                          >
                            Cancel
                          </Button>
                        ) : null}
                      </div>
                    ) : (
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge tone="success">
                          Configured{draft.notion_token_hint ? ` · ${draft.notion_token_hint}` : ""}
                        </Badge>
                        <Button size="sm" variant="ghost" onClick={() => setEnteringNotionToken(true)}>
                          Replace
                        </Button>
                        <Button
                          size="sm"
                          variant={notionClearConfirm ? "danger" : "ghost"}
                          busy={busy === "notion-token"}
                          onClick={() => void clearNotionToken()}
                        >
                          {notionClearConfirm ? "Confirm clear token" : "Clear"}
                        </Button>
                      </div>
                    )}
                    <p className="text-[11px] text-muted">
                      Stored only in the encrypted DPAPI vault — never in config.json and never
                      shown again. Replace or Clear only.
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <Button size="sm" busy={busy === "notion-test"} onClick={() => void testNotionConnection()}>
                      Test Connection
                    </Button>
                    {notionConnection ? (
                      <span role="status" aria-live="polite">
                        <Badge tone="muted">{notionConnection}</Badge>
                      </span>
                    ) : null}
                  </div>
                  <Toggle
                    checked={draft.notion_auto_export}
                    onChange={(value) =>
                      setDraft((current) => ({ ...current, notion_auto_export: value }))
                    }
                    label="Auto-export summaries to Notion"
                    hint="Runs after each successful summary; an offline or rate-limited export warns without failing the summary."
                  />
                </div>
              </div>
  );
}
