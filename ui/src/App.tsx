import { useState } from "react";
import { Sidebar } from "./components/Sidebar";
import { ModulePlaceholder } from "./components/ModulePlaceholder";
import { NAV_ITEMS } from "./nav";
import { Analysis } from "./pages/Analysis";
import { Apps } from "./pages/Apps";
import { Cleanup } from "./pages/Cleanup";
import { Dashboard } from "./pages/Dashboard";
import { Performance } from "./pages/Performance";
import { Processes } from "./pages/Processes";
import { Reports } from "./pages/Reports";
import { Services } from "./pages/Services";
import { Startup } from "./pages/Startup";
import { Storage } from "./pages/Storage";

export default function App() {
  const [active, setActive] = useState("dashboard");
  const item = NAV_ITEMS.find((n) => n.id === active) ?? NAV_ITEMS[0];

  return (
    <div className="flex h-full">
      <Sidebar active={active} onSelect={setActive} />
      <main className="min-w-0 flex-1 overflow-y-auto">
        {item.id === "dashboard" ? (
          <Dashboard onNavigate={setActive} />
        ) : item.id === "analysis" ? (
          <Analysis onNavigate={setActive} />
        ) : item.id === "processes" ? (
          <Processes />
        ) : item.id === "apps" ? (
          <Apps />
        ) : item.id === "startup" ? (
          <Startup />
        ) : item.id === "services" ? (
          <Services />
        ) : item.id === "cleanup" ? (
          <Cleanup />
        ) : item.id === "performance" ? (
          <Performance onNavigate={setActive} />
        ) : item.id === "storage" ? (
          <Storage />
        ) : item.id === "reports" ? (
          <Reports onNavigate={setActive} />
        ) : (
          <ModulePlaceholder item={item} />
        )}
      </main>
    </div>
  );
}
