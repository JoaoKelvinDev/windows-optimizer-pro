import { useEffect, useState } from "react";
import { Sidebar } from "./components/Sidebar";
import { NAV_ITEMS, NAVIGATE_EVENT, type Navigate } from "./nav";
import { Analysis } from "./pages/Analysis";
import { Apps } from "./pages/Apps";
import { Cleanup } from "./pages/Cleanup";
import { Dashboard } from "./pages/Dashboard";
import { Drivers } from "./pages/Drivers";
import { History } from "./pages/History";
import { Optimize } from "./pages/Optimize";
import { Performance } from "./pages/Performance";
import { Processes } from "./pages/Processes";
import { Reports } from "./pages/Reports";
import { Settings } from "./pages/Settings";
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

  useEffect(() => {
    const go = (e: Event) => {
      const screen = (e as CustomEvent<unknown>).detail;
      if (typeof screen === "string" && NAV_ITEMS.some((n) => n.id === screen)) {
        setActiveScreen(screen);
        setFocus(null);
      }
    };
    window.addEventListener(NAVIGATE_EVENT, go);
    return () => window.removeEventListener(NAVIGATE_EVENT, go);
  }, []);

  return (
    <div className="flex h-full">
      <Sidebar active={active} onSelect={(s) => setActive(s)} />
      <main className="relative min-w-0 flex-1 scroll-pb-28 overflow-y-auto">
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
        ) : item.id === "drivers" ? (
          <Drivers />
        ) : item.id === "cleanup" ? (
          <Cleanup />
        ) : item.id === "performance" ? (
          <Performance onNavigate={setActive} />
        ) : item.id === "storage" ? (
          <Storage />
        ) : item.id === "optimize" ? (
          <Optimize onNavigate={setActive} />
        ) : item.id === "history" ? (
          <History />
        ) : item.id === "reports" ? (
          <Reports onNavigate={setActive} />
        ) : (
          <Settings />
        )}
      </main>
    </div>
  );
}
