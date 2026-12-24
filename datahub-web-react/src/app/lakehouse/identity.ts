type DatasetIdentity = {
    urn: string;
    platform?: { urn: string } | null;
    env?: string | null;
    siblingsSearch?: { total: number; searchResults: { entity: DatasetIdentity }[] } | null;
};

export const ICEBERG_PLATFORM = 'urn:li:dataPlatform:iceberg';

export function isIcebergUrn(urn: string) {
    return urn.startsWith(`urn:li:dataset:(${ICEBERG_PLATFORM},`) && urn.endsWith(')');
}

// A table name is not unique across catalogs. Only accept an explicit, unambiguous sibling relation.
export function icebergIdentity(dataset?: DatasetIdentity | null): string | undefined {
    // DataHub may merge a primary sibling's platform into the profile, but preserves the routed URN.
    if (!dataset?.urn) return undefined;
    if (isIcebergUrn(dataset.urn)) return dataset.urn;
    if (!dataset.urn.startsWith('urn:li:dataset:(urn:li:dataPlatform:trino,')) return undefined;
    const siblings = dataset.siblingsSearch;
    if (!siblings || siblings.total !== siblings.searchResults.length) return undefined;
    const matches = siblings.searchResults.filter(({ entity }) =>
        entity.platform?.urn === ICEBERG_PLATFORM && isIcebergUrn(entity.urn) && !!dataset.env && entity.env === dataset.env);
    return matches.length === 1 ? matches[0].entity.urn : undefined;
}
