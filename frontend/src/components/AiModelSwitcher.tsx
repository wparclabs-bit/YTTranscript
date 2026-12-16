import { useMemo, useState } from "react";
import { Bot, ChevronDown, Pin, Settings2 } from "lucide-react";
import { getBridge } from "../lib/bridge";
import { formatContextWindow } from "../lib/contextBudget";
import { useI18n } from "../lib/I18nContext";
import { resolveModelCapabilities } from "../lib/sharedCatalog";
import type { Config } from "../lib/types";
import { Badge } from "./ui";

type AiModelSwitcherProps = {
  config: Config;
  onConfigChanged: (config: Config) => void;
  onOpenSettings: () => void;
  onToast?: (message: string) => void;
  /** M2.3: apply a saved model's paired prompt preset after switching. */
  onPromptPresetSelected?: (presetId: string) => void;
};

function savedHasOverrides(
  saved: Config["ai_saved_models"][number] | undefined,
): boolean {
  return Boolean(
    saved &&
      (saved.chunk_char_limit != null ||
        saved.max_tokens != null ||
        saved.temperature != null ||
        saved.prompt_preset_id),
  );
}

function contextLabelFor(model: string, providerKind?: string): string | null {
  if (!model.trim()) return null;
  const caps = resolveModelCapabilities(model, providerKind);
  return caps.matched ? formatContextWindow(caps.contextWindowTokens) : null;
}

/**
 * Compact one-click switcher for Saved / Recent Models and Provider
 * Profiles. Placed beside the Prompt Preset selector in NewBatch and
 * ManualSummarize; secrets are never shown here (status badge only).
 */
export function AiModelSwitcher({ config, onConfigChanged, onOpenSettings, onToast, onPromptPresetSelected }: AiModelSwitcherProps) {
  const bridge = getBridge();
  const { t, formatError } = useI18n();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);

  const profiles = config.ai_profiles ?? [];
  const activeProfile =
    profiles.find((profile) => profile.id === config.ai_active_profile_id) ?? profiles[0];
  const activeModel = (config.ai_active_model || activeProfile?.default_model || "").trim();
  const modelWarning = !activeModel;
  const keyWarning =
    activeProfile?.requires_key && activeProfile.api_key_status !== "configured";
  const activeContextLabel = contextLabelFor(activeModel, activeProfile?.kind);
  const activeSaved = (config.ai_saved_models ?? []).find(
    (saved) => saved.profile_id === activeProfile?.id && saved.model === activeModel,
  );

  const profileLabel = (profileId: string) =>
    profiles.find((profile) => profile.id === profileId)?.label ?? profileId;

  const rows = useMemo(() => {
    const seen = new Set<string>();
    const built: Array<{
      profile_id: string; model: string; label: string; pinned: boolean; recent: boolean;
      hasOverrides: boolean; contextLabel: string | null;
    }> = [];
    const push = (profile_id: string, model: string, pinned: boolean, recent: boolean) => {
      const key = `${profile_id}::${model}`;
      const existing = built.find((row) => `${row.profile_id}::${row.model}` === key);
      if (existing) {
        existing.pinned = existing.pinned || pinned;
        existing.recent = existing.recent || recent;
        return;
      }
      if (seen.has(key)) return;
      seen.add(key);
      const saved = (config.ai_saved_models ?? []).find(
        (item) => item.profile_id === profile_id && item.model === model,
      );
      built.push({
        profile_id, model,
        label: `${profileLabel(profile_id)} · ${model}`,
        pinned, recent,
        hasOverrides: savedHasOverrides(saved),
        contextLabel: contextLabelFor(
          model,
          profiles.find((profile) => profile.id === profile_id)?.kind,
        ),
      });
    };
    for (const saved of config.ai_saved_models ?? []) push(saved.profile_id, saved.model, true, false);
    for (const recent of config.ai_recent_models ?? []) push(recent.profile_id, recent.model, false, true);
    for (const profile of profiles) {
      if (profile.default_model?.trim()) push(profile.id, profile.default_model, false, false);
    }
    return built;
    // profileLabel is stable enough for this presentational list.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [config.ai_saved_models, config.ai_recent_models, profiles]);

  const activate = async (profileId: string, model: string) => {
    // M2.3: capture the paired prompt preset before switching; applied on
    // success below (the parent still owns the prompt, so the user can
    // change it manually afterward).
    const pairedPresetId = (config.ai_saved_models ?? []).find(
      (saved) => saved.profile_id === profileId && saved.model === model,
    )?.prompt_preset_id;
    setBusy(true);
    const result = await bridge.set_active_ai_selection(profileId, model);
    setBusy(false);
    if (result.ok && result.data) {
      onConfigChanged(result.data.config);
      setOpen(false);
      if (pairedPresetId) onPromptPresetSelected?.(pairedPresetId);
    } else {
      onToast?.(formatError(result, t("aiSwitcher.switchFailed")));
    }
  };

  if (!activeProfile) return null;

  return (
    <div className="relative">
      <span className="mb-1.5 block text-[12px] font-medium text-secondary">{t("aiSwitcher.label")}</span>
      <button
        type="button"
        disabled={busy}
        onClick={() => setOpen((value) => !value)}
        className="flex h-9 w-full items-center gap-2 rounded-lg border border-subtle bg-input px-3 text-left text-[13px] text-ink transition-colors hover:border-strong disabled:opacity-50"
      >
        <Bot className="h-4 w-4 shrink-0 text-accent-text" />
        <span className="min-w-0 flex-1 truncate">
          {modelWarning
            ? t("aiSwitcher.noModelSelected", { profile: activeProfile.label })
            : `${activeProfile.label} · ${activeModel}`}
        </span>
        {modelWarning ? (
          <Badge tone="warning">{t("aiSwitcher.noModelBadge")}</Badge>
        ) : keyWarning ? (
          <Badge
            tone={
              activeProfile.api_key_status === "locked_other_pc" ||
              activeProfile.api_key_status === "corrupt"
                ? "danger"
                : "warning"
            }
          >
            {activeProfile.api_key_status === "locked_other_pc"
              ? t("aiSwitcher.lockedBadge")
              : activeProfile.api_key_status === "corrupt"
                ? t("aiSwitcher.corruptBadge")
                : t("aiSwitcher.noKeyBadge")}
          </Badge>
        ) : null}
        {activeContextLabel ? (
          <span
            aria-label={t("aiSwitcher.contextWindow", { context: activeContextLabel })}
            title={t("aiSwitcher.contextWindow", { context: activeContextLabel })}
          >
            <Badge>{activeContextLabel}</Badge>
          </span>
        ) : null}
        {savedHasOverrides(activeSaved) ? (
          <Badge tone="accent">{t("aiSwitcher.customTuning")}</Badge>
        ) : null}
        <ChevronDown className={`h-4 w-4 shrink-0 text-muted transition-transform ${open ? "rotate-180" : ""}`} />
      </button>

      {open ? (
        <div className="absolute left-0 right-0 top-full z-40 mt-1 max-h-[380px] overflow-y-auto rounded-xl border border-strong bg-surface p-1.5 shadow-2xl">
          {rows.length === 0 ? (
            <div className="px-3 py-3 text-[12px] text-muted">{t("aiSwitcher.noSavedRecent")}</div>
          ) : (
            rows.map((row) => {
              const isActive = row.profile_id === activeProfile.id && row.model === activeModel;
              return (
                <button
                  key={`${row.profile_id}::${row.model}`}
                  type="button"
                  disabled={busy}
                  onClick={() => void activate(row.profile_id, row.model)}
                  className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[13px] transition-colors hover:bg-hover ${
                    isActive ? "bg-accent-soft text-ink" : "text-secondary"
                  }`}
                >
                  {row.pinned ? <Pin className="h-3.5 w-3.5 shrink-0 text-accent-text" /> : null}
                  <span className="min-w-0 flex-1 truncate">{row.label}</span>
                  {row.contextLabel ? <Badge>{row.contextLabel}</Badge> : null}
                  {row.hasOverrides ? <Badge tone="accent">{t("aiSwitcher.customTuning")}</Badge> : null}
                  {row.pinned ? <Badge tone="accent">{t("aiSwitcher.pinned")}</Badge> : null}
                  {!row.pinned && row.recent ? <Badge>{t("aiSwitcher.recent")}</Badge> : null}
                  {isActive ? <Badge tone="success">{t("aiSwitcher.active")}</Badge> : null}
                </button>
              );
            })
          )}
          <button
            type="button"
            onClick={() => {
              setOpen(false);
              onOpenSettings();
            }}
            className="mt-1 flex w-full items-center gap-2 rounded-lg border-t border-subtle px-2.5 py-2 text-left text-[13px] text-accent-text transition-colors hover:bg-hover"
          >
            <Settings2 className="h-3.5 w-3.5" />
            {t("aiSwitcher.openAiSettings")}
          </button>
        </div>
      ) : null}
    </div>
  );
}
