import type { Page, View } from './views';

const labels = {
    dataset: 'Dataset', uuid: 'Iceberg table UUID', catalog: 'Catalog', schema: 'Schema', criticality: 'Business criticality',
    monitored: 'Monitored datasets', healthy: 'Healthy', warning: 'Warning', critical: 'Critical', recovering: 'Recovering',
    stable: 'Stable', incomplete: 'Unknown or incomplete', averageScore: 'Average health score', insights: 'Active insights',
    incidents: 'Open incidents', collected: 'Last successful collection', estimatedSmallFiles: 'Estimated small files',
    verdict: 'File layout verdict', status: 'Unified status', score: 'Health score', previous: 'Previous health',
    message: 'Health message', insightIds: 'Collector insights', completeness: 'Measurement completeness',
    evaluated: 'Last evaluated', policyVersion: 'Applied policy version', cap: 'Critical score cap explanation',
    files: 'Data files', bytes: 'Data size', averageBytes: 'Average file size', minBytes: 'Smallest file',
    maxBytes: 'Largest file', smallFiles: 'Small files', smallPercent: 'Small files (%)', targetBytes: 'Target file size',
    partitions: 'Partition count', skew: 'Partition skew', maxFiles: 'Max files per partition',
    partition: 'Partition', partitionHealth: 'Partition health', snapshots: 'Snapshots', created: 'Created in 24 hours',
    frequency: 'Commits per hour', oldestMs: 'Oldest snapshot age', batchThreshold: 'Batch limits', streamThreshold: 'Streaming limits',
    manifests: 'Manifests', manifestBytes: 'Manifest size', entries: 'Manifest entries', averageEntries: 'Average entries per manifest',
    warningLimit: 'Warning threshold', criticalLimit: 'Critical threshold', deleteFiles: 'Delete files', equalityDeletes: 'Equality deletes',
    positionDeletes: 'Position deletes', deleteBytes: 'Delete file size', deletePercent: 'Delete ratio', logBytes: 'Metadata log',
    statistics: 'Statistics files', estimatedOrphans: 'Estimated orphan files', liveBytes: 'Live data',
    queries: 'Total queries', succeeded: 'Successful queries', failed: 'Failed queries', failurePercent: 'Failure rate',
    peakHourly: 'Peak Hourly Query Volume', p50Ms: 'P50 latency', p90Ms: 'P90 latency', p99Ms: 'P99 latency',
    durationMs: 'Average execution time', latencyMs: 'Latency', cpuMs: 'CPU time', memoryBytes: 'Peak memory',
    inputBytes: 'Input bytes', outputBytes: 'Output bytes', inputRows: 'Input rows', outputRows: 'Output rows',
    queueMs: 'Queue time', analysisMs: 'Analysis time', planningMs: 'Planning time', queryId: 'Query ID',
    errorType: 'Error type', errorCode: 'Error code', source: 'Source', host: 'Host', user: 'User',
    severity: 'Severity', finding: 'Finding', condition: 'Trigger condition', measured: 'Measured', threshold: 'Threshold',
    first: 'First detected', last: 'Last detected', explanation: 'Explanation', remediation: 'Remediation',
    configured: 'Compaction configured', eligible: 'Eligible for compaction', lastSuccess: 'Last successful maintenance',
    operation: 'Operation', requested: 'Requested', jobStatus: 'Job status', before: 'Before', after: 'After',
    recommendation: 'Recommendation', updated: 'Updated', updatedBy: 'Updated by', change: 'Change', version: 'Version',
    rule: 'Rule', description: 'Description', result: 'Result', suppressed: 'Suppressed by H-rule', dimension: 'Dimension',
    penalty: 'Penalty', weight: 'Weight', observed: 'Observed', label: 'Group', count: 'Count', domain: 'Domain',
    freshnessMs: 'Time since last commit', state: 'State', averageQueueMs: 'Average queue wait', executionMs: 'Execution time',
    wallMs: 'Total wall time', averageCpuMs: 'Average CPU per query', averageMemoryBytes: 'Average memory',
};

export type Metric = keyof typeof labels;
export type Row = Partial<Record<Metric, string | number | boolean | null>> & {urn?: string; incidentUrn?: string};
export const metricNames = labels;

const layout: Metric[] = ['files','bytes','averageBytes','minBytes','maxBytes','smallFiles','smallPercent','targetBytes','partitions','skew','maxFiles'];
const snapshot: Metric[] = ['snapshots','created','frequency','oldestMs','freshnessMs','batchThreshold','streamThreshold','status'];
const manifest: Metric[] = ['manifests','manifestBytes','entries','averageEntries','warningLimit','criticalLimit','status'];
const storage: Metric[] = ['liveBytes','deleteFiles','equalityDeletes','positionDeletes','deleteBytes','deletePercent','logBytes','statistics','estimatedOrphans'];
const resource: Metric[] = ['queries','failed','failurePercent','cpuMs','memoryBytes','durationMs'];
const query: Metric[] = ['queryId','observed','latencyMs','cpuMs','memoryBytes','source','host','errorType','errorCode'];
const insight: Metric[] = ['dataset','finding','severity','partition','condition','measured','threshold','first','last','explanation','remediation'];

export const summaries: Partial<Record<View, Metric[]>> = {
    overview: ['monitored','healthy','warning','critical','recovering','stable','incomplete','averageScore','bytes','files','estimatedSmallFiles','insights','incidents','collected'],
    health: ['verdict','status','score','previous','message','insightIds','completeness','evaluated','policyVersion','cap','uuid','catalog','schema','criticality'],
    files: layout, snapshots: snapshot, manifests: manifest, storage,
    queries: ['queries','succeeded','failed','failurePercent','peakHourly','p50Ms','p90Ms','p99Ms','durationMs','cpuMs','memoryBytes','inputBytes','outputBytes','inputRows','outputRows','queueMs','analysisMs','planningMs','executionMs','averageQueueMs','wallMs'],
    maintenance: ['configured','eligible','lastSuccess','recommendation'],
};

export const columns: Partial<Record<View, Metric[]>> = {
    tables: ['dataset','status','score','verdict','bytes','files','averageBytes','smallFiles','smallPercent','snapshots','manifests','configured','evaluated','message'],
    partitions: ['dataset','partition','partitionHealth','files','bytes','averageBytes','minBytes','maxBytes','smallPercent','skew','insightIds'],
    snapshots: ['dataset',...snapshot], manifests: ['dataset',...manifest], storage: ['dataset',...storage],
    queries: ['queryId','state',...query.slice(1)], users: ['user',...resource,'averageCpuMs','averageMemoryBytes'], insights: insight,
    maintenance: ['dataset','operation','requested','jobStatus','configured','eligible','lastSuccess','before','after','recommendation'],
    policies: ['updated','updatedBy','version','change'],
};

export const evidenceColumns = {
    rules: ['rule','description','threshold','measured','result','suppressed','explanation'],
    dimensions: ['dimension','weight','penalty','explanation'],
    insights: insight,
    transitions: ['observed','previous','verdict'],
    slowest: query, highestMemory: query,
} satisfies Record<string, Metric[]>;

export const charts = {
    distribution: ['Health distribution','count','tables'], health: ['Health trend · 7 days','score','tables'],
    problem: ['Lowest health scores','score','tables'], largest: ['Largest datasets','bytes','storage'],
    small: ['Small-file distribution','count','tables'], snapshotGrowth: ['Snapshot accumulation','snapshots','snapshots'],
    manifestGrowth: ['Manifest accumulation','manifests','manifests'], stale: ['Freshness violations','count','insights'],
    domains: ['Health by domain','averageScore','tables'], maintenance: ['Datasets requiring maintenance','count','maintenance'],
    growth: ['Storage growth','bytes','storage'], daily: ['Daily query volume','queries','queries'],
    hourly: ['Hourly query volume','queries','queries'], buckets: ['Latency buckets','queries','queries'],
    errors: ['Errors by type and code','count','queries'], coaccess: ['Co-accessed tables','queries','queries'],
    sources: ['Query sources','queries','queries'], hosts: ['Hosts','queries','queries'],
    topUsers: ['Top users by volume','queries','users'], cpu: ['Top users by CPU','cpuMs','users'],
    memory: ['Top users by peak memory','memoryBytes','users'], userTrend: ['User activity','queries','users'],
    clients: ['Client applications','queries','users'], catalogs: ['Tables by catalog','count','tables'],
    findings: ['Findings by type','count','insights'], failures: ['Failed queries by day','failed','queries'],
} satisfies Record<string, [string,Metric,Page]>;

export const hints: Partial<Record<Metric,string>> = {
    estimatedOrphans: 'Heuristic estimate. Physical orphan objects have not been verified.',
    peakHourly: 'Largest number of queries in an hourly bucket. This measures volume.',
    score: 'Backend score after dimension penalties and any critical cap.',
    verdict: 'Primary file-layout evaluation using H and U rules.',
    smallPercent: 'Percentage of evaluated files below the effective small-file threshold.',
    skew: 'Skew reported for the evaluated partitions.',
};

export function formatMetric(metric: Metric, value: Row[Metric]) {
    if (value === undefined || value === null || value === '') return 'Unavailable';
    if (typeof value === 'boolean') return value ? 'Yes' : 'No';
    if (['evaluated','collected','observed','first','last','requested','updated','lastSuccess'].includes(metric)) {
        const date = new Date(value);
        return Number.isNaN(date.getTime()) ? 'Unavailable' : date.toLocaleString();
    }
    if (typeof value !== 'number') return value;
    if (/bytes$/i.test(metric)) {
        const exponent = value > 0 ? Math.max(0, Math.min(5, Math.floor(Math.log2(value)/10))) : 0;
        return `${(value / 1024 ** exponent).toLocaleString(undefined,{maximumFractionDigits:2})} ${['B','KiB','MiB','GiB','TiB','PiB'][exponent]}`;
    }
    if (metric.endsWith('Ms')) {
        const unit = [[86400000,'d'],[3600000,'h'],[60000,'min'],[1000,'s']] as const;
        const [scale, suffix] = unit.find(([factor]) => value >= factor) ?? [1,'ms'];
        return `${(value / scale).toLocaleString()} ${suffix}`;
    }
    if (metric.endsWith('Percent')) return `${value.toLocaleString()}%`;
    if (metric === 'skew') return `${value.toLocaleString()}×`;
    return value.toLocaleString();
}
