"use client";

import { useState } from "react";

type CatalogPhotoProps = {
  url: string;
  alt: string;
};

// La route proxy peut répondre 404/503 : sans repli, la carte affiche une
// image cassée. Bloc gris temporaire en attendant une vraie clé stockée en base.
export function CatalogPhoto({ url, alt }: CatalogPhotoProps) {
  const [missing, setMissing] = useState(false);

  if (missing) {
    return (
      <div
        className="catalog-card-photo-fallback"
        role="img"
        aria-label="Image manquante"
      >
        Image manquante
      </div>
    );
  }

  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img
      className="catalog-card-photo"
      src={url}
      alt={alt}
      loading="lazy"
      decoding="async"
      width={240}
      height={160}
      onError={() => setMissing(true)}
    />
  );
}
