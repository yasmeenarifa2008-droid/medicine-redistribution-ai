import { useI18n } from "../i18n/I18nContext";

function LanguageSelector() {
  const { language, setLanguage, languages } = useI18n();

  return (
    <select
      aria-label="Select platform language"
      className="form-select form-select-sm"
      style={{ width: "auto", maxWidth: "150px" }}
      value={language}
      onChange={(e) => setLanguage(e.target.value, true)}
    >
      {languages.map((lang) => (
        <option key={lang.code} value={lang.code}>
          {lang.nativeName}
        </option>
      ))}
    </select>
  );
}

export default LanguageSelector;
