import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { updatePreferredLanguage } from "../services/api";
import { SUPPORTED_LANGUAGES, TRANSLATIONS } from "./translations";

const I18nContext = createContext({
  language: "en",
  dir: "ltr",
  setLanguage: () => {},
  t: (key) => key,
  languages: SUPPORTED_LANGUAGES,
});

export function I18nProvider({ children, initialLanguage }) {
  const [language, setLanguageState] = useState(() => {
    const saved = initialLanguage || localStorage.getItem("medconnect_lang") || "en";
    return TRANSLATIONS[saved] ? saved : "en";
  });

  const meta = useMemo(
    () => SUPPORTED_LANGUAGES.find((item) => item.code === language) || SUPPORTED_LANGUAGES[0],
    [language]
  );

  useEffect(() => {
    document.documentElement.lang = language;
    document.documentElement.dir = meta.dir;
    localStorage.setItem("medconnect_lang", language);
  }, [language, meta.dir]);

  const setLanguage = useCallback(async (nextLang, persistBackend = true) => {
    if (!TRANSLATIONS[nextLang]) return;
    setLanguageState(nextLang);
    localStorage.setItem("medconnect_lang", nextLang);
    if (persistBackend && sessionStorage.getItem("access_token")) {
      try {
        await updatePreferredLanguage(nextLang);
      } catch {
        // Keep local preference even if offline
      }
    }
  }, []);

  const t = useCallback(
    (key, fallback) => {
      return TRANSLATIONS[language]?.[key] ?? TRANSLATIONS.en[key] ?? fallback ?? key;
    },
    [language]
  );

  const value = useMemo(
    () => ({ language, dir: meta.dir, setLanguage, t, languages: SUPPORTED_LANGUAGES, meta }),
    [language, meta, setLanguage, t]
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

// eslint-disable-next-line react-refresh/only-export-components
export function useI18n() {
  return useContext(I18nContext);
}
