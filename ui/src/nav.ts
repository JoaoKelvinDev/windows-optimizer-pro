import {
  Activity,
  AppWindow,
  Brush,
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
  /** Fase/etapa em que o módulo fica funcional (ARCHITECTURE.md 12). */
  availableIn: string;
  /** O que o módulo fará — exibido enquanto ainda não está implementado. */
  summary: string;
}

/** Ordem exata da sidebar definida na especificação (13.2). */
export const NAV_ITEMS: NavItem[] = [
  { id: "dashboard", label: "Dashboard", icon: LayoutDashboard, availableIn: "Fase 2 (2A)",
    summary: "Saúde geral, CPU, RAM e disco em tempo real, alertas e recomendações prioritárias." },
  { id: "analysis", label: "Análise completa", icon: ScanSearch, availableIn: "Fase 3",
    summary: "Varredura somente leitura de todos os módulos, com progresso individual por etapa." },
  { id: "processes", label: "Processos", icon: Activity, availableIn: "Fase 2 (2B)",
    summary: "Processos em execução com consumo, caminho, assinatura digital e classificação." },
  { id: "apps", label: "Aplicativos instalados", icon: AppWindow, availableIn: "Fase 2 (2C)",
    summary: "Programas instalados, fabricante, tamanho, tipo e método oficial de desinstalação." },
  { id: "startup", label: "Inicialização", icon: Rocket, availableIn: "Fase 2 (2D)",
    summary: "Itens que iniciam com o Windows: Registro, pastas de inicialização e tarefas agendadas." },
  { id: "services", label: "Serviços do Windows", icon: Server, availableIn: "Fase 2 (2E)",
    summary: "Serviços, dependências, tipo de inicialização e classificação de criticidade." },
  { id: "cleanup", label: "Limpeza inteligente", icon: Brush, availableIn: "Fase 3 (3B)",
    summary: "Arquivos temporários e caches por categoria, com critério, risco e prévia exata." },
  { id: "storage", label: "Armazenamento", icon: HardDrive, availableIn: "Fase 2 (2F)",
    summary: "Ocupação por unidade, pastas e arquivos maiores, navegação por diretórios." },
  { id: "performance", label: "Desempenho", icon: Gauge, availableIn: "Fase 3 (3C)",
    summary: "Gargalos identificados com evidências, período observado e nível de confiança." },
  { id: "optimize", label: "Otimização inteligente", icon: Sparkles, availableIn: "Fase 4 (4F)",
    summary: "Recomendações da análise numa lista revisável: modos Segura, Personalizada e Avançada, com dupla confirmação." },
  { id: "reports", label: "Relatórios", icon: FileText, availableIn: "Fase 3 (3D)",
    summary: "Relatório de cada análise completa, com índice de saúde e recomendações; exportação em HTML." },
  { id: "history", label: "Histórico", icon: History, availableIn: "Fase 5 (5A)",
    summary: "Todas as operações registradas, com filtros e opção de reversão." },
  { id: "settings", label: "Configurações", icon: Settings, availableIn: "Fase 5",
    summary: "Intervalo de atualização, retenção de histórico e preferências." },
];

/** Troca de tela; `focus` (opcional) é o id de um item a abrir na tela de destino (ex.: vindo de uma recomendação). */
export type Navigate = (screen: string, focus?: string) => void;

/** Troca de tela a partir de componentes sem `onNavigate` (ex.: o fim de um plano no PlanFlow). O App escuta este evento. */
export const NAVIGATE_EVENT = "wop:navigate";
export function openScreen(screen: string): void {
  window.dispatchEvent(new CustomEvent(NAVIGATE_EVENT, { detail: screen }));
}
