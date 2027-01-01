import { expect, test } from "vitest";
import { aiCalls, aiNotice, author, engineOf } from "./ai";

const step = (etape: string, details: any, statut = "termine") => engineOf({ etape, statut, details });

test("without a model, no step claims one", () => {
  expect(step("planification", { planifie_par: "simule" })).toBe("calcul");
  expect(step("debat", { pour: { redige_par: "simule" }, contre: { redige_par: "gabarit" } })).toBe("calcul");
  expect(step("redaction", { redige_par: "llm_simule" })).toBe("calcul");
  expect(aiCalls([{ modele: "mock" }, { modele: "mock" }])).toBe(0);
  expect(author("llm_simule")).toBe("un gabarit écrit en code");
});

test("a model that answered is shown", () => {
  expect(step("planification", { planifie_par: "bedrock" })).toBe("mixte");
  expect(step("debat", { pour: { redige_par: "bedrock" }, contre: { redige_par: "gabarit" } })).toBe("mixte");
  expect(step("redaction", { redige_par: "llm:claude" })).toBe("ia");
  expect(aiCalls([{ modele: "claude" }, { modele: "mock" }])).toBe(1);
  expect(author("llm:claude")).toBe("l'IA (claude)");
});

test("a refused model is not shown as the author, and the person is told", () => {
  expect(step("planification", { planifie_par: "repli_code" })).toBe("calcul");
  expect(step("redaction", { essais: [{ resultat: "echec_llm" }] }, "echec")).toBe("calcul");
  expect(aiNotice({ raison: "accès refusé par Amazon Bedrock", partout: true })).toContain("accès refusé par Amazon Bedrock");
  expect(aiNotice(null)).toBeNull();
});
