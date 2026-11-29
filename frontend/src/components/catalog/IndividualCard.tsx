import { CatalogPhoto } from "./CatalogPhoto";
import type { CatalogIndividual } from "@/types/catalog";

export type IndividualCardProps = CatalogIndividual;

export function IndividualCard({
  code,
  photo,
  observationsLabel,
}: IndividualCardProps) {
  return (
    <article className="catalog-card">
      <CatalogPhoto url={photo.url} alt={photo.alt} />
      <p className="catalog-card-code">{code}</p>
      <p className="catalog-card-observations">{observationsLabel}</p>
    </article>
  );
}
