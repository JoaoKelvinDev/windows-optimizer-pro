import { useState } from "react";
import { Sidebar } from "./components/Sidebar";
import { ModulePlaceholder } from "./components/ModulePlaceholder";
import { NAV_ITEMS } from "./nav";
import { Apps } from "./pages/Apps";
import { Dashboard } from "./pages/Dashboard";
import { Processes } from "./pages/Processes";

export default function App() {
  const [active, setActive] = useState("dashboard");
  const item = NAV_ITEMS.find((n) => n.id === active) ?? NAV_ITEMS[0];

  return (
    <div className="flex h-full">
      <Sidebar active={active} onSelect={setActive} />
      <main className="min-w-0 flex-1 overflow-y-auto">
        {item.id === "dashboard" ? (
          <Dashboard />
        ) : item.id === "processes" ? (
          <Processes />
        ) : item.id === "apps" ? (
          <Apps />
        ) : (
          <ModulePlaceholder item={item} />
        )}
      </main>
    </div>
  );
}
