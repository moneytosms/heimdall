"use client";

import { createContext, useContext } from "react";

export const PreviewContext = createContext(false);

export function usePreviewMode(): boolean {
  return useContext(PreviewContext);
}
