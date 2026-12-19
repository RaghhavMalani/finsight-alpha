// Plain names for Kenneth R. French's ten-industry codes.
const INDUSTRY: Record<string, string> = {
  NoDur: "Nondurables",
  Durbl: "Durables",
  Manuf: "Manufacturing",
  Enrgy: "Energy",
  HiTec: "Technology",
  Telcm: "Telecoms",
  Shops: "Shops",
  Hlth: "Health",
  Utils: "Utilities",
  Other: "Other",
};
export const industry = (code: string) => INDUSTRY[code] ?? code;
