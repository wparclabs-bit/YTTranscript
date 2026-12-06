import { createContext } from "react";
import type { MermaidEditorialRender } from "../lib/types";

/** One document's batch results, keyed by the exact Mermaid fence source. */
export type EditorialBatchMap = Map<string, MermaidEditorialRender>;

/**
 * `undefined` = no batch in scope (a diagram used standalone keeps its own
 * bridge call), `null` = the single batch request is still in flight, and a
 * `Map` = results are ready and every diagram must read from it.
 */
export const EditorialBatchContext = createContext<
  EditorialBatchMap | null | undefined
>(undefined);
