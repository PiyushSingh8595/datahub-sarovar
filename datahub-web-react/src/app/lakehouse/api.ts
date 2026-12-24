import { resolveRuntimePath } from '@utils/runtimeBasePath';

import { isIcebergUrn } from './identity';
import { charts, evidenceColumns, metricNames, Row } from './metrics';
import type { ReadRequest, Topic, View } from './views';

export type Parameter = {
    key: string;
    label: string;
    value: number;
    unit: string;
    minimum?: number;
    maximum?: number;
    step?: number;
};
export type Policy = {
    id: string;
    kind: 'threshold' | 'rule';
    version: string;
    active: boolean;
    editable: boolean;
    parameters: Parameter[];
    updated?: string;
    updatedBy?: string;
    description?: string;
};
export type PolicyChange = Pick<Policy,'kind'|'id'|'version'|'active'> & {values: Record<string,number>};
export type Analysis = {facts: string; causes: string; recommendations: string};
export type Report = {
    summary: Row;
    rows: Row[];
    total: number;
    collected?: string;
    coverage?: string;
    charts: Partial<Record<keyof typeof charts, Row[]>>;
    evidence: Partial<Record<keyof typeof evidenceColumns, Row[]>>;
    policies: Policy[];
};

const invalid = 'The operations service returned an incompatible response.';
function requireValid(condition: unknown): asserts condition {
    if (!condition) throw new Error(invalid);
}
function record(value: unknown): value is Record<string,unknown> {
    return !!value && typeof value === 'object' && !Array.isArray(value);
}
function stringField(value: unknown): string {
    requireValid(typeof value === 'string' && value.trim().length);
    return value;
}
function optionalText(value: unknown) {
    return value == null ? undefined : stringField(value);
}
function numeric(value: unknown): number {
    requireValid(typeof value === 'number' && Number.isFinite(value));
    return value;
}
function optionalNumber(value: unknown) {
    return value == null ? undefined : numeric(value);
}
function parsePolicy(input: unknown): Policy {
    requireValid(record(input) && Array.isArray(input.parameters));
    requireValid(input.kind === 'rule' || input.kind === 'threshold');
    requireValid(typeof input.active === 'boolean');
    const keys = new Set<string>();
    const parameters = input.parameters.map((item: unknown) => {
        requireValid(record(item));
        const key = stringField(item.key);
        requireValid(/^[a-zA-Z0-9_.-]{1,100}$/.test(key) && !keys.has(key));
        keys.add(key);
        return {key,label:stringField(item.label),unit:optionalText(item.unit) ?? '',value:numeric(item.value),
            minimum:optionalNumber(item.minimum),maximum:optionalNumber(item.maximum),step:optionalNumber(item.step)};
    });
    return {
        id:stringField(input.id),kind:input.kind,version:stringField(input.version),active:input.active,
        editable:input.editable === true,parameters,updated:optionalText(input.updated),updatedBy:optionalText(input.updatedBy),
        description:optionalText(input.description),
    };
}
function parseRow(input: unknown, urn?: string): Row {
    requireValid(record(input));
    const row: Row = {};
    if (input.urn != null) {
        const id = stringField(input.urn);
        requireValid(isIcebergUrn(id) && (!urn || urn === id));
        row.urn = id;
    }
    if (input.incidentUrn != null) {
        row.incidentUrn = stringField(input.incidentUrn);
        requireValid(row.incidentUrn.startsWith('urn:li:incident:'));
    }
    for (const [key, value] of Object.entries(input)) {
        if (!Object.hasOwn(metricNames, key)) continue;
        requireValid(value === null || typeof value === 'boolean' || typeof value === 'string' ||
            (typeof value === 'number' && Number.isFinite(value)));
        Object.assign(row, {[key]:value});
    }
    return row;
}
function groups<K extends string>(input: unknown, allowed: Record<K,unknown>, urn?: string) {
    const result: Partial<Record<K,Row[]>> = {};
    if (input == null) return result;
    requireValid(record(input));
    for (const key in allowed) {
        const rows = input[key];
        if (rows == null) continue;
        requireValid(Array.isArray(rows) && rows.length <= 200);
        result[key] = rows.map((row: unknown) => parseRow(row,urn));
    }
    return result;
}
export function parseReport(input: unknown, request: ReadRequest): Report {
    requireValid(record(input) && input.urn === request.urn && Array.isArray(input.rows));
    const total = numeric(input.total);
    requireValid(Number.isSafeInteger(total) && total >= input.rows.length && input.rows.length <= request.limit);
    const policies = input.policies ?? [];
    requireValid(Array.isArray(policies));
    return {
        summary:parseRow(input.summary ?? {},request.urn),rows:input.rows.map((row: unknown)=>parseRow(row,request.urn)),
        total,collected:optionalText(input.collected),coverage:optionalText(input.coverage),
        charts:groups(input.charts,charts,request.urn),evidence:groups(input.evidence,evidenceColumns,request.urn),
        policies:policies.map(parsePolicy),
    };
}

const messages: Record<number,string> = {
    401: 'Your DataHub session has expired. Sign in again.',
    403: 'You do not have permission to view or change these operations.',
    404: 'The operations gateway is unavailable in this deployment.',
    409: 'The policy changed during editing. Refresh to load its current version.',
    422: 'The service rejected the supplied parameters.',
    429: 'The service is busy. Try again later.',
    503: 'The operations adapter is not configured.',
};

async function post(action: View | 'save-policy' | 'analysis', body: ReadRequest | PolicyChange | {urn:string;topic:Topic}, signal: AbortSignal): Promise<unknown> {
    const controller = new AbortController();
    const cancel = () => controller.abort();
    if (signal.aborted) cancel();
    signal.addEventListener('abort',cancel);
    const timeout = window.setTimeout(cancel,action === 'analysis' ? 48000 : 20000);
    try {
        const response = await fetch(resolveRuntimePath(`/api/lakehouse/${action}`),{
            method:'POST',credentials:'same-origin',redirect:'error',cache:'no-store',signal:controller.signal,
            headers:{'Content-Type':'application/json','X-DataHub-Lakehouse':'1'},body:JSON.stringify(body),
        });
        if (!response.ok) throw new Error(messages[response.status] ?? 'Unable to load operations. Try again later.');
        if (!response.headers.get('Content-Type')?.includes('application/json')) throw new Error(invalid);
        return await response.json();
    } catch (error) {
        if (controller.signal.aborted) throw new Error('The request timed out. Refresh before retrying a change.');
        if (error instanceof TypeError) throw new Error('Unable to reach the operations service.');
        if (error instanceof SyntaxError) throw new Error(invalid);
        throw error;
    } finally {
        window.clearTimeout(timeout);
        signal.removeEventListener('abort',cancel);
    }
}
export async function getReport(view: View, request: ReadRequest, signal: AbortSignal) {
    return parseReport(await post(view,request,signal),request);
}
export async function savePolicy(input: PolicyChange, signal: AbortSignal) {
    const response = await post('save-policy',input,signal);
    requireValid(record(response) && response.saved === true);
}
export async function analyze(urn: string,topic: Topic,signal: AbortSignal): Promise<Analysis> {
    const result = await post('analysis',{urn,topic},signal);
    requireValid(record(result) && result.urn === urn);
    return {facts:stringField(result.facts),causes:stringField(result.causes),recommendations:stringField(result.recommendations)};
}
