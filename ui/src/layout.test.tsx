import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DetailPanel } from "./components/DetailPanel";
import { Sidebar } from "./components/Sidebar";

const proto = Element.prototype as { scrollIntoView?: unknown };
const original = proto.scrollIntoView;
afterEach(() => {
  cleanup();
  proto.scrollIntoView = original;
});

describe("menu lateral em janelas estreitas", () => {
  it("troca de tela mesmo quando scrollIntoView devolve uma Promise (WebView2 atual)", () => {
    proto.scrollIntoView = vi.fn(() => Promise.resolve());
    const { rerender } = render(<Sidebar active="dashboard" onSelect={() => {}} />);
    rerender(<Sidebar active="drivers" onSelect={() => {}} />);
    expect(screen.getByRole("button", { name: "Drivers" })).toHaveAttribute("aria-current", "page");
  });

  it("o botão mostra os nomes; escolher uma tela ou apertar Esc recolhe", () => {
    const onSelect = vi.fn();
    render(<Sidebar active="dashboard" onSelect={onSelect} />);
    const show = () => fireEvent.click(screen.getByRole("button", { name: "Mostrar os nomes do menu" }));
    show();
    expect(screen.getByRole("button", { name: "Recolher o menu" })).toHaveAttribute("aria-expanded", "true");
    fireEvent.keyDown(window, { key: "Escape" });
    show();
    fireEvent.click(screen.getByRole("button", { name: "Processos" }));
    expect(onSelect).toHaveBeenCalledWith("processes");
    expect(screen.getByRole("button", { name: "Mostrar os nomes do menu" })).toHaveAttribute("aria-expanded", "false");
  });
});

describe("painel de detalhes", () => {
  it("fecha pelo botão e por Esc, mas não enquanto há uma revisão aberta", () => {
    const onClose = vi.fn();
    const { rerender } = render(<DetailPanel label="Detalhes" onClose={onClose}><div role="dialog" /></DetailPanel>);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();
    rerender(<DetailPanel label="Detalhes" onClose={onClose}>texto</DetailPanel>);
    fireEvent.keyDown(window, { key: "Escape" });
    fireEvent.click(screen.getByRole("button", { name: "Fechar detalhes" }));
    expect(onClose).toHaveBeenCalledTimes(2);
  });
});