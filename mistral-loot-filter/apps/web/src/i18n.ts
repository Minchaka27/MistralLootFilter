/**
 * The page's own texts, in French and English. The player picks the language
 * with the toggle in the header; the choice persists in localStorage.
 */

import { useEffect, useState } from "react";

export type Locale = "en" | "fr";

const DICTIONARIES = {
    en: {
        title: "MistralLootFilter",
        subtitle: "Generate a Path of Exile 2 loot filter adapted to your build.",
        buildUrl: "Build URL (poeplanner, Maxroll, poe.ninja…)",
        buildUrlHint: "Some sites block automated fetching (Cloudflare); prefer the zip export then.",
        buildZip: "Build export (.zip)",
        buildText: "Or describe your build",
        buildTextPlaceholder: "Class: Witch, Ascendancy: Infernalist, main skills: Ignite…",
        strictness: "Strictness",
        strictnessLenient: "Lenient",
        strictnessStandard: "Standard",
        strictnessStrict: "Strict",
        strictnessVeryStrict: "Very strict",
        threshold: "High-value threshold (chaos orbs)",
        league: "League (empty = current challenge league)",
        generate: "Generate my filter",
        generating: "Generating… this can take a minute (the LLM reads your build).",
        result: "Your filter",
        buildSummary: "Detected build",
        highValueCount: "high-value items protected",
        warnings: "Warnings",
        issues: "Validation",
        noIssues: "No validation issue: syntax is valid and high-value items stay shown.",
        download: "Download .filter",
        copy: "Copy",
        copied: "Copied!",
        editor: "Edit the rules",
        editorHint: "Edit the filter text, then validate. High-value items can never end up hidden.",
        validate: "Validate",
        sync: "Sync to my PoE account",
        syncAccount: "PoE account name",
        syncButton: "Push filter to account",
        syncHint: "Requires the developer app to be registered with Grinding Gear Games.",
        error: "Something went wrong",
        pending: "Run status",
        installHint: "Install the .filter in Documents/My Games/Path of Exile 2, then select it in the game settings.",
    },
    fr: {
        title: "MistralLootFilter",
        subtitle: "Générez un loot filter Path of Exile 2 adapté à votre build.",
        buildUrl: "URL du build (poeplanner, Maxroll, poe.ninja…)",
        buildUrlHint: "Certains sites bloquent la lecture automatisée (Cloudflare) ; préférez l'export zip.",
        buildZip: "Export du build (.zip)",
        buildText: "Ou décrivez votre build",
        buildTextPlaceholder: "Classe : Witch, Ascendancy : Infernalist, skills : Ignite…",
        strictness: "Strictness (niveau de filtrage)",
        strictnessLenient: "Lenient",
        strictnessStandard: "Standard",
        strictnessStrict: "Strict",
        strictnessVeryStrict: "Very strict",
        threshold: "Seuil de haute valeur (orbes de chaos)",
        league: "Ligue (vide = ligue challenge en cours)",
        generate: "Générer mon filter",
        generating: "Génération en cours… cela peut prendre une minute (le LLM lit votre build).",
        result: "Votre filter",
        buildSummary: "Build détecté",
        highValueCount: "objets de haute valeur protégés",
        warnings: "Avertissements",
        issues: "Validation",
        noIssues: "Aucun problème de validation : syntaxe valide et objets de haute valeur toujours affichés.",
        download: "Télécharger le .filter",
        copy: "Copier",
        copied: "Copié !",
        editor: "Modifier les règles",
        editorHint: "Modifiez le texte du filter puis validez. Les objets de haute valeur ne peuvent jamais être masqués.",
        validate: "Valider",
        sync: "Synchroniser avec mon compte PoE",
        syncAccount: "Nom du compte PoE",
        syncButton: "Envoyer le filter sur le compte",
        syncHint: "Nécessite l'enregistrement de l'app développeur auprès de Grinding Gear Games.",
        error: "Une erreur est survenue",
        pending: "Statut de la génération",
        installHint: "Installez le .filter dans Documents/My Games/Path of Exile 2, puis sélectionnez-le dans les options du jeu.",
    },
} as const;

export type Texts = (typeof DICTIONARIES)[Locale];

export function useLocale(): [Locale, Texts, (locale: Locale) => void] {
    const [locale, setLocale] = useState<Locale>("en");

    useEffect(() => {
        const stored = window.localStorage.getItem("mlf-locale");
        if (stored === "fr" || stored === "en") {
            setLocale(stored);
        }
    }, []);

    const choose = (next: Locale) => {
        setLocale(next);
        window.localStorage.setItem("mlf-locale", next);
    };

    return [locale, DICTIONARIES[locale], choose];
}
