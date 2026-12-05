import "server-only";

import { S3Client } from "@aws-sdk/client-s3";

import { getCatalogPool } from "./postgres-gateway";

export type PhotoRecord = {
  id: number;
  delivery: string;
  original_filename: string;
};

// Le rôle PostgreSQL est limité à 5 connexions : une requête par vignette
// saturait l'API au chargement de la grille. Les photos étant immuables après
// ingestion, on ne lit chaque id qu'une fois par processus et on partage la
// lecture entre requêtes simultanées.
const photoLookups = new Map<string, Promise<PhotoRecord | null>>();

export function findPhoto(id: string): Promise<PhotoRecord | null> {
  if (!/^\d+$/.test(id)) return Promise.resolve(null);

  let lookup = photoLookups.get(id);
  if (!lookup) {
    if (photoLookups.size >= 5000) photoLookups.clear();
    lookup = getCatalogPool()
      .query<PhotoRecord>(
        `select id, delivery, original_filename from photos where id = $1`,
        [id],
      )
      .then(({ rows }) => rows[0] ?? null)
      .catch((error: unknown) => {
        // Une panne transitoire ne doit pas figer un id en erreur définitive.
        photoLookups.delete(id);
        throw error;
      });
    photoLookups.set(id, lookup);
  }
  return lookup;
}

let client: S3Client | undefined;

export function getS3Client(): S3Client {
  if (
    !process.env.S3_ENDPOINT_URL ||
    !process.env.S3_REGION ||
    !process.env.S3_BUCKET ||
    !process.env.AWS_ACCESS_KEY_ID ||
    !process.env.AWS_SECRET_ACCESS_KEY
  ) {
    throw new Error("Variables S3 manquantes pour servir une photo");
  }
  client ??= new S3Client({
    endpoint: process.env.S3_ENDPOINT_URL,
    region: process.env.S3_REGION,
    credentials: {
      accessKeyId: process.env.AWS_ACCESS_KEY_ID,
      secretAccessKey: process.env.AWS_SECRET_ACCESS_KEY,
    },
  });
  return client;
}
