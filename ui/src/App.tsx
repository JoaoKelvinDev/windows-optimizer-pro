import { useState } from "react";
import { Sidebar } from "./components/Sidebar";
import { ModulePlaceholder } from "./components/ModulePlaceholder";
import { NAV_ITEMS, type Navigate } from "./nav";
import { Analysis } from "./pages/Analysis";
import { Apps } from "./pages/Apps";
import { Cleanup } from "./pages/Cleanup";
import { Dashboard } from "./pages/Dashboard";
import { Optimize } from "./pages/Optimize";
import { Performance } from "./pages/Performance";
import { Processes } from "./pages/Processes";
import { Reports } from "./pages/Reports";
import { Services } from "./pages/Services";
import { Startup } from "./pages/Startup";
import { Storage } from "./pages/Storage";

export default function App() {
  const [active, setActiveScreen] = useState("dashboard");
  const [focus, setFocus] = useState<string | null>(null);
  const item = NAV_ITEMS.find((n) => n.id === active) ?? NAV_ITEMS[0];
  const setActive: Navigate = (screen, target) => {
    setActiveScreen(screen);
    setFocus(target ?? null);
  };

  return (
    <div className="flex h-full">
      <Sidebar active={active} onSelect={(s) => setActive(s)} />
      <main className="min-w-0 flex-1 overflow-y-auto">
        {item.id === "dashboard" ? (
          <Dashboard onNavigate={setActive} />
        ) : item.id === "analysis" ? (
          <Analysis onNavigate={setActive} />
        ) : item.id === "processes" ? (
          <Processes onNavigate={setActive} />
        ) : item.id === "apps" ? (
          <Apps />
        ) : item.id === "startup" ? (
          <Startup focusId={focus} />
        ) : item.id === "services" ? (
          <Services />
        ) : item.id === "cleanup" ? (
          <Cleanup />
        ) : item.id === "performance" ? (
          <Performance onNavigate={setActive} />
        ) : item.id === "storage" ? (
          <Storage />
        ) : item.id === "optimize" ? (
          <Optimize onNavigate={setActive} />
        ) : item.id === "reports" ? (
          <Reports onNavigate={setActive} />
        ) : (
          <ModulePlaceholder item={item} />
        )}
      </main>
    </div>
  );
}
