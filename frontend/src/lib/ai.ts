/** What really ran in an analysis, read from its trace: a language model, or rules and templates written in code. */
export type Step = { etape: string; statut: string; details?: any; preuves?: string[]; duree_ms?: number };
export type Engine = "calcul" | "ia" | "mixte";

const CODE = ["gabarit", "simule", "llm_simule", "repli_code", "plafond_quotidien_atteint", "code"];
export const byModel = (who?: string | null): boolean => !!who && !CODE.includes(who);

/** « un gabarit écrit en code » or « l'IA (nom du modèle) ». */
export const author = (who?: string | null): string =>
  !byModel(who) ? "un gabarit écrit en code" : who!.startsWith("llm:") ? `l'IA (${who!.slice(4)})` : "l'IA (Bedrock)";

/** The model only plans, argues and writes; the code checks its choices and sentences. Steps not reached yet have no engine. */
export function engineOf(s: Step): Engine | null {
  const d = s.details ?? {};
  if (s.statut === "a_faire" || s.statut === "en_cours") return null;
  if (s.etape === "planification") return byModel(d.planifie_par) ? "mixte" : "calcul";
  if (s.etape === "debat") return byModel(d.pour?.redige_par) || byModel(d.contre?.redige_par) ? "mixte" : "calcul";
  if (s.etape === "redaction") return byModel(d.redige_par) ? "ia" : "calcul";
  return "calcul";
}

/** Answers of a real model only (analyses saved before this rule also listed the simulated ones). */
export const aiCalls = (usage?: { modele: string }[] | null): number => (usage || []).filter((u) => u.modele !== "mock").length;

export function aiNotice(x?: { raison: string; partout: boolean } | null): string | null {
  if (!x) return null;
  return x.partout
    ? `L'IA n'a pas pu être utilisée (${x.raison}). Les textes viennent de gabarits écrits en code ; les calculs et le verdict ne changent pas.`
    : `L'IA n'a pas répondu à toutes les étapes (${x.raison}). Des gabarits écrits en code ont pris le relais ; les calculs et le verdict ne changent pas.`;
}
