import { useQuery } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import { useEffect, useState } from "react";

import { useAppName } from "@/app-name";
import { getFilterStatus, generateFilter, poePush, validateFilter } from "@/api/generated/sdk.gen";
import type { GenerateFilterOutput, ValidationIssue } from "@/api/generated/types.gen";
import { useLocale } from "@/i18n";
import type { Locale } from "@/i18n";

const STRICTNESS_LEVELS = ["lenient", "standard", "strict", "very_strict"] as const;
type Strictness = (typeof STRICTNESS_LEVELS)[number];

const readZipAsBase64 = (file: File): Promise<string> =>
    new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => {
            const result = String(reader.result ?? "");
            resolve(result.slice(result.indexOf(",") + 1));
        };
        reader.onerror = () => reject(reader.error);
        reader.readAsDataURL(file);
    });

const highValueNames = (result: GenerateFilterOutput): string[] =>
    (result.plan?.rules ?? [])
        .filter((rule) => rule.comment?.startsWith("High value"))
        .flatMap((rule) =>
            (rule.conditions ?? [])
                .filter((condition) => condition.field === "BaseType")
                .map((condition) => String(condition.value)),
        );

const Home = () => {
    const appName = useAppName();
    const [locale, texts, chooseLocale] = useLocale();

    const [buildUrl, setBuildUrl] = useState("");
    const [buildText, setBuildText] = useState("");
    const [zipBase64, setZipBase64] = useState<string | null>(null);
    const [strictness, setStrictness] = useState<Strictness>("standard");
    const [threshold, setThreshold] = useState(50);
    const [league, setLeague] = useState("");

    const [executionId, setExecutionId] = useState<string | null>(null);
    const [filterText, setFilterText] = useState("");
    const [editorIssues, setEditorIssues] = useState<ValidationIssue[] | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [copied, setCopied] = useState(false);
    const [syncAccount, setSyncAccount] = useState("");
    const [syncMessage, setSyncMessage] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);

    const statusQuery = useQuery({
        queryKey: ["filter-status", executionId],
        queryFn: () =>
            getFilterStatus({
                path: { execution_id: executionId ?? "" },
                throwOnError: true,
            }),
        enabled: executionId !== null,
        refetchInterval: (query) => (query.state.data?.result ? false : 2000),
    });

    const result = statusQuery.data?.result ?? null;

    useEffect(() => {
        if (result) {
            setFilterText(result.filter_text);
        }
    }, [result]);

    const onGenerate = async () => {
        setError(null);
        setEditorIssues(null);
        setSyncMessage(null);
        setBusy(true);
        try {
            const response = await generateFilter({
                body: {
                    build_url: buildUrl || null,
                    build_text: buildText || null,
                    build_zip_base64: zipBase64,
                    strictness,
                    high_value_threshold: threshold,
                    league,
                    locale,
                },
                throwOnError: true,
            });
            setExecutionId(response.execution_id);
        } catch (cause) {
            setError(cause instanceof Error ? cause.message : String(cause));
        } finally {
            setBusy(false);
        }
    };

    const onValidate = async () => {
        setError(null);
        try {
            const response = await validateFilter({
                body: {
                    filter_text: filterText,
                    high_value_names: result ? highValueNames(result) : [],
                },
                throwOnError: true,
            });
            setEditorIssues(response.issues);
        } catch (cause) {
            setError(cause instanceof Error ? cause.message : String(cause));
        }
    };

    const onSync = async () => {
        setError(null);
        setSyncMessage(null);
        try {
            const response = await poePush({
                body: {
                    account: syncAccount,
                    filter_name: appName,
                    filter_text: filterText,
                },
                throwOnError: true,
            });
            setSyncMessage(`${response.status}${response.filter_id ? ` (id ${response.filter_id})` : ""}`);
        } catch (cause) {
            setSyncMessage(cause instanceof Error ? cause.message : String(cause));
        }
    };

    const onCopy = async () => {
        await navigator.clipboard.writeText(filterText);
        setCopied(true);
        setTimeout(() => setCopied(false), 2000);
    };

    const strictnessLabel: Record<Strictness, string> = {
        lenient: texts.strictnessLenient,
        standard: texts.strictnessStandard,
        strict: texts.strictnessStrict,
        very_strict: texts.strictnessVeryStrict,
    };

    return (
        <main className="mx-auto flex min-h-full max-w-3xl flex-col gap-6 p-8 text-neutral-200">
            <header className="flex items-start justify-between gap-4">
                <div>
                    <h1 className="text-3xl font-semibold">{appName}</h1>
                    <p className="mt-1 text-sm text-neutral-400">{texts.subtitle}</p>
                </div>
                <div className="flex gap-1 rounded border border-neutral-700 p-1 text-sm">
                    {(["en", "fr"] as Locale[]).map((option) => (
                        <button
                            key={option}
                            type="button"
                            onClick={() => chooseLocale(option)}
                            className={`rounded px-2 py-1 ${
                                locale === option ? "bg-neutral-700 text-white" : "text-neutral-400"
                            }`}
                        >
                            {option.toUpperCase()}
                        </button>
                    ))}
                </div>
            </header>

            <section className="flex flex-col gap-4 rounded-lg border border-neutral-800 bg-neutral-900 p-6">
                <label className="flex flex-col gap-1 text-sm">
                    <span>{texts.buildUrl}</span>
                    <input
                        type="url"
                        value={buildUrl}
                        onChange={(event) => setBuildUrl(event.target.value)}
                        placeholder="https://poeplanner.com/…"
                        className="rounded border border-neutral-700 bg-neutral-950 p-2"
                    />
                    <span className="text-xs text-neutral-500">{texts.buildUrlHint}</span>
                </label>
                <label className="flex flex-col gap-1 text-sm">
                    <span>{texts.buildZip}</span>
                    <input
                        type="file"
                        accept=".zip"
                        onChange={async (event) => {
                            const file = event.target.files?.[0];
                            setZipBase64(file ? await readZipAsBase64(file) : null);
                        }}
                        className="text-sm"
                    />
                </label>
                <label className="flex flex-col gap-1 text-sm">
                    <span>{texts.buildText}</span>
                    <textarea
                        value={buildText}
                        onChange={(event) => setBuildText(event.target.value)}
                        placeholder={texts.buildTextPlaceholder}
                        rows={3}
                        className="rounded border border-neutral-700 bg-neutral-950 p-2"
                    />
                </label>
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                    <label className="flex flex-col gap-1 text-sm">
                        <span>{texts.strictness}</span>
                        <select
                            value={strictness}
                            onChange={(event) => setStrictness(event.target.value as Strictness)}
                            className="rounded border border-neutral-700 bg-neutral-950 p-2"
                        >
                            {STRICTNESS_LEVELS.map((level) => (
                                <option key={level} value={level}>
                                    {strictnessLabel[level]}
                                </option>
                            ))}
                        </select>
                    </label>
                    <label className="flex flex-col gap-1 text-sm">
                        <span>{texts.threshold}</span>
                        <input
                            type="number"
                            min={1}
                            value={threshold}
                            onChange={(event) => setThreshold(Number(event.target.value))}
                            className="rounded border border-neutral-700 bg-neutral-950 p-2"
                        />
                    </label>
                    <label className="flex flex-col gap-1 text-sm">
                        <span>{texts.league}</span>
                        <input
                            type="text"
                            value={league}
                            onChange={(event) => setLeague(event.target.value)}
                            className="rounded border border-neutral-700 bg-neutral-950 p-2"
                        />
                    </label>
                </div>
                <button
                    type="button"
                    onClick={onGenerate}
                    disabled={busy || (!buildUrl && !buildText && !zipBase64)}
                    className="rounded bg-amber-600 px-4 py-2 font-medium text-white disabled:opacity-40"
                >
                    {texts.generate}
                </button>
            </section>

            {error && (
                <p className="rounded border border-red-800 bg-red-950 p-3 text-sm text-red-300">
                    {texts.error}: {error}
                </p>
            )}

            {executionId && !result && (
                <p className="rounded border border-neutral-800 bg-neutral-900 p-3 text-sm text-neutral-400">
                    {texts.pending}: {statusQuery.data?.status ?? "…"} — {texts.generating}
                </p>
            )}

            {result && (
                <>
                    <section className="flex flex-col gap-3 rounded-lg border border-neutral-800 bg-neutral-900 p-6">
                        <h2 className="text-xl font-semibold">{texts.result}</h2>
                        <p className="text-sm text-neutral-400">
                            {texts.buildSummary}:{" "}
                            {[result.build.character_class, result.build.ascendancy, result.build.level]
                                .filter(Boolean)
                                .join(" ") || "—"}{" "}
                            · {result.high_value_count ?? 0} {texts.highValueCount}
                        </p>
                        {result.warnings.length > 0 && (
                            <div className="text-sm">
                                <h3 className="font-medium text-amber-400">{texts.warnings}</h3>
                                <ul className="list-disc pl-5 text-amber-200/80">
                                    {result.warnings.map((warning) => (
                                        <li key={warning}>{warning}</li>
                                    ))}
                                </ul>
                            </div>
                        )}
                        <div className="text-sm">
                            <h3 className="font-medium">{texts.issues}</h3>
                            {result.issues.length === 0 ? (
                                <p className="text-emerald-400">{texts.noIssues}</p>
                            ) : (
                                <ul className="list-disc pl-5">
                                    {result.issues.map((issue, index) => (
                                        <li
                                            key={`${index}-${issue.message}`}
                                            className={issue.severity === "error" ? "text-red-400" : "text-amber-300"}
                                        >
                                            {issue.message}
                                        </li>
                                    ))}
                                </ul>
                            )}
                        </div>
                        <div className="flex flex-wrap gap-2">
                            <a
                                href={`/api/v1/filters/${executionId}/download`}
                                className="rounded bg-amber-600 px-4 py-2 text-sm font-medium text-white"
                            >
                                {texts.download}
                            </a>
                            <button
                                type="button"
                                onClick={onCopy}
                                className="rounded border border-neutral-700 px-4 py-2 text-sm"
                            >
                                {copied ? texts.copied : texts.copy}
                            </button>
                        </div>
                        <p className="text-xs text-neutral-500">{texts.installHint}</p>
                    </section>

                    <section className="flex flex-col gap-3 rounded-lg border border-neutral-800 bg-neutral-900 p-6">
                        <h2 className="text-xl font-semibold">{texts.editor}</h2>
                        <p className="text-xs text-neutral-500">{texts.editorHint}</p>
                        <textarea
                            value={filterText}
                            onChange={(event) => setFilterText(event.target.value)}
                            rows={14}
                            className="w-full rounded border border-neutral-700 bg-neutral-950 p-3 font-mono text-xs"
                        />
                        <div className="flex flex-wrap items-center gap-2">
                            <button
                                type="button"
                                onClick={onValidate}
                                className="rounded border border-neutral-700 px-4 py-2 text-sm"
                            >
                                {texts.validate}
                            </button>
                            {editorIssues && (
                                <span
                                    className={
                                        editorIssues.some((issue) => issue.severity === "error")
                                            ? "text-sm text-red-400"
                                            : "text-sm text-emerald-400"
                                    }
                                >
                                    {editorIssues.length === 0
                                        ? texts.noIssues
                                        : editorIssues.map((issue) => issue.message).join(" · ")}
                                </span>
                            )}
                        </div>
                    </section>

                    <section className="flex flex-col gap-3 rounded-lg border border-neutral-800 bg-neutral-900 p-6">
                        <h2 className="text-xl font-semibold">{texts.sync}</h2>
                        <p className="text-xs text-neutral-500">{texts.syncHint}</p>
                        <div className="flex flex-wrap items-end gap-2">
                            <label className="flex flex-col gap-1 text-sm">
                                <span>{texts.syncAccount}</span>
                                <input
                                    type="text"
                                    value={syncAccount}
                                    onChange={(event) => setSyncAccount(event.target.value)}
                                    className="rounded border border-neutral-700 bg-neutral-950 p-2"
                                />
                            </label>
                            <a
                                href="/api/v1/sync/poe/authorize"
                                className="rounded border border-neutral-700 px-4 py-2 text-sm"
                            >
                                OAuth
                            </a>
                            <button
                                type="button"
                                onClick={onSync}
                                disabled={!syncAccount}
                                className="rounded bg-amber-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-40"
                            >
                                {texts.syncButton}
                            </button>
                        </div>
                        {syncMessage && <p className="text-sm text-neutral-400">{syncMessage}</p>}
                    </section>
                </>
            )}
        </main>
    );
};

export const Route = createFileRoute("/app")({
    staticData: { landing: true },
    component: Home,
});
