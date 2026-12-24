export const pages = {
    overview: 'Overview',
    tables: 'Table Health',
    partitions: 'Partition Health',
    snapshots: 'Snapshots',
    manifests: 'Manifests',
    storage: 'Storage Hygiene',
    queries: 'Query Performance',
    users: 'User Analytics',
    insights: 'Insights',
    maintenance: 'Maintenance',
    policies: 'Policies and Configuration',
};

export const tabs = {
    health: 'Health Overview',
    files: 'File Layout',
    partitions: 'Partitions',
    snapshots: 'Snapshots',
    manifests: 'Manifests',
    storage: 'Storage Hygiene',
    queries: 'Query Performance',
    users: 'User Analytics',
    maintenance: 'Maintenance History',
    analysis: 'AI Analysis',
};

export type Page = keyof typeof pages;
export type Tab = keyof typeof tabs;
export type View = Exclude<Page | Tab, 'analysis'>;
export const topics = {...tabs, impact: 'Downstream impact'};
export type Topic = Exclude<keyof typeof topics, 'analysis' | 'files'>;

export function isPage(value: string): value is Page {
    return Object.hasOwn(pages, value);
}

export function isTab(value: string): value is Tab {
    return Object.hasOwn(tabs, value);
}

export const statuses = ['CRITICAL', 'WARNING', 'RECOVERING', 'HEALTHY', 'STABLE', 'EMPTY', 'UNKNOWN', 'ERROR', 'SKIPPED', 'INCOMPLETE'];

export const filters = {
    search: 'Search', catalog: 'Catalog', schema: 'Schema', domain: 'Domain', owner: 'Owner',
    environment: 'Environment', workload: 'Workload type', status: 'Status', minScore: 'Minimum score',
    maxScore: 'Maximum score', from: 'From', to: 'Through',
};

export type Filters = Partial<Record<keyof typeof filters, string>>;
export type ReadRequest = {
    urn?: string;
    offset: number;
    limit: number;
    filters: Filters;
    sort?: string;
    descending?: boolean;
    scope?: 'latest' | 'lastTen';
};
