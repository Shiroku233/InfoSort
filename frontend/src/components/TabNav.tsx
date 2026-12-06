export type Tab = "import" | "library" | "run";

interface TabNavProps {
  tab: Tab;
  selectedCount: number;
  onSelect: (tab: Tab) => void;
}

export default function TabNav({ tab, selectedCount, onSelect }: TabNavProps) {
  const tabs: [Tab, string][] = [
    ["import", "导入"],
    ["library", "库"],
    ["run", `运行${selectedCount ? ` · ${selectedCount}` : ""}`],
  ];
  return (
    <nav className="tabs">
      {tabs.map(([key, label]) => (
        <button key={key} className={tab === key ? "tab active" : "tab"} onClick={() => onSelect(key)}>
          {label}
        </button>
      ))}
    </nav>
  );
}
