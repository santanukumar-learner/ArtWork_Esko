import { useSyncExternalStore, type ButtonHTMLAttributes, type ReactNode } from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";
import { CircleCheck, CircleDashed, CircleHelp, CircleX } from "lucide-react";
import type { ResultState } from "@/types";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export const buttonVariants = cva("button", {
  variants: { variant: { primary: "button-primary", outline: "button-outline", ghost: "button-ghost", selected: "button-selected" },
    size: { normal: "", small: "button-small", icon: "button-icon" } },
  defaultVariants: { variant: "outline", size: "normal" },
});

export function Button({ className, variant, size, type = "button", ...props }:
  ButtonHTMLAttributes<HTMLButtonElement> & VariantProps<typeof buttonVariants>) {
  return <button type={type} className={cn(buttonVariants({ variant, size }), className)} {...props} />;
}

const subscribeToClient = () => () => undefined;

export function useClientReady() {
  return useSyncExternalStore(subscribeToClient, () => true, () => false);
}

export const resultLabels: Record<ResultState, string> = {
  PASS: "Pass", FAIL: "Fail", NEEDS_REVIEW: "Needs review", NOT_ASSESSED: "Not assessed",
};
export const resultStates = Object.keys(resultLabels) as ResultState[];

export function StateBadge({ state, children }: { state: ResultState; children?: ReactNode }) {
  const Icon = { PASS: CircleCheck, FAIL: CircleX, NEEDS_REVIEW: CircleHelp, NOT_ASSESSED: CircleDashed }[state];
  return <span className={`state-badge state-${state.toLowerCase()}`}><Icon size={13} aria-hidden="true" />{children ?? resultLabels[state]}</span>;
}

export function readable(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  if (Array.isArray(value)) return value.map(readable).filter(Boolean).join(" · ");
  const item = value as Record<string, unknown>;
  return Object.entries(item).filter(([, field]) => field !== null && field !== undefined && field !== "").map(([key, field]) =>
    `${key.replaceAll("_", " ")} · ${readable(field)}`).join("\n");
}

export function humanize(text: string) {
  return text.replaceAll("_", " ").replace(/^\w/, (letter) => letter.toUpperCase());
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { ...init, cache: "no-store" });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    const detail = data?.detail;
    const message = Array.isArray(detail) ? detail.map((item) => item.msg ?? String(item)).join(". ") : readable(detail);
    throw new ApiError(message || `Request could not complete (${response.status}).`, response.status);
  }
  return response.json() as Promise<T>;
}

export function json(payload: object): RequestInit {
  return { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) };
}

