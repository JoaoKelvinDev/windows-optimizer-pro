import {
  Activity,
  AppWindow,
  Brush,
  CircuitBoard,
  FileText,
  Gauge,
  HardDrive,
  History,
  LayoutDashboard,
  Rocket,
  ScanSearch,
  Server,
  Settings,
  Sparkles,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  id: string;
  label: string;
  icon: LucideIcon;
}

/** Ordem da sidebar definida na especificação (13.2), mais Drivers (pedido do usuário, Etapa D-1). */
export const NAV_ITEMS: NavItem[] = [
  { id: "dashboard", label: "Dashboard", icon: LayoutDashboard },
  { id: "analysis", label: "Análise completa", icon: ScanSearch },
  { id: "processes", label: "Processos", icon: Activity },
  { id: "apps", label: "Aplicativos instalados", icon: AppWindow },
  { id: "startup", label: "Inicialização", icon: Rocket },
  { id: "services", label: "Serviços do Windows", icon: Server },
  { id: "drivers", label: "Drivers", icon: CircuitBoard },
  { id: "cleanup", label: "Limpeza inteligente", icon: Brush },
  { id: "storage", label: "Armazenamento", icon: HardDrive },
  { id: "performance", label: "Desempenho", icon: Gauge },
  { id: "optimize", label: "Otimização inteligente", icon: Sparkles },
  { id: "reports", label: "Relatórios", icon: FileText },
  { id: "history", label: "Histórico", icon: History },
  { id: "settings", label: "Configurações", icon: Settings },
];

/** Troca de tela; `focus` (opcional) é o id de um item a abrir na tela de destino (ex.: vindo de uma recomendação). */
export type Navigate = (screen: string, focus?: string) => void;

/** Troca de tela a partir de componentes sem `onNavigate` (ex.: o fim de um plano no PlanFlow). O App escuta este evento. */
export const NAVIGATE_EVENT = "wop:navigate";
export function openScreen(screen: string): void {
  window.dispatchEvent(new CustomEvent(NAVIGATE_EVENT, { detail: screen }));
}
