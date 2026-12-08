// Correspondance entre la livraison en base et le dossier du bucket.
const DELIVERY_FOLDERS: Record<string, string> = {
  catalogue_20261029_miraceti: "2026-11-06_catalogue_tt",
};

export type PhotoKeySource = {
  delivery: string;
  original_filename: string;
};

// TEMPORAIRE : la livraison mélange AAAAMMJJ, JJMMAAAA, YYMMDD et JJMMAA.
// On essaie ces écritures pour éviter les vignettes cassées, mais deviner une
// clé reste fragile. À supprimer quand l'ingestion écrira photos.storage_key :
// l'API lira alors une clé exacte au lieu de reconstruire le nom du fichier.
function dateVariants(date: string): readonly string[] {
  if (!/^\d{8}$/.test(date)) return [date];

  const year = date.slice(0, 4);
  const month = date.slice(4, 6);
  const day = date.slice(6, 8);
  return [
    date,
    `${day}${month}${year}`,
    `${year.slice(2)}${month}${day}`,
    `${day}${month}${year.slice(2)}`,
  ];
}

export function resolveS3KeyCandidates(
  photo: PhotoKeySource,
): readonly string[] | null {
  const deliveryFolder = DELIVERY_FOLDERS[photo.delivery];
  if (!deliveryFolder) return null;

  const extension = photo.original_filename.match(/\.[^.]+$/)?.[0] ?? "";
  const [side, code, dateBlock, ...rest] = photo.original_filename
    .slice(0, photo.original_filename.length - extension.length)
    .split("_");
  if (!side || !code || !dateBlock || !/^[DG]$/.test(side)) return null;
  if (!/^TUTR\d{4}$/.test(code)) return null;

  const prefix = side === "D" ? "DD" : "DG";
  const folder = `curated/catalogue/photos/${deliveryFolder}/${code}`;
  // Certains noms n'ont pas de suffixe après la date : l'extension est
  // assemblée à part pour éviter une clé finissant par un tiret bas.
  const key = (date: string): string =>
    `${folder}/${[prefix, code, ...(date ? [date] : []), ...rest].join("_")}${extension}`;

  return [
    ...new Set([key(dateBlock), key(""), ...dateVariants(dateBlock).map(key)]),
  ];
}
