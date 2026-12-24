import { Table } from '@components';
import React from 'react';
import { useTranslation } from 'react-i18next';

import { Muted, Panel, Scroll, Stack } from './layout';
import type { View } from './views';

const thresholds = [
    ['TARGET_MB','512 MB'],['SMALL_FILE_PCT','0.125'],['HEALTHY_AVG_PCT','0.75'],
    ['AVG_FILE_SIZE','—','128 MB','32 MB'],['SMALL_RATIO','—','30%','60%'],['FILES_PER_PARTITION','—','500','2000'],
    ['PARTITION_SKEW','—','10×','50×'],['SNAPSHOT_COUNT_BATCH','—','100','500'],['SNAPSHOT_COUNT_STREAM','—','500','2000'],
    ['MANIFEST_FILES','—','200','1000'],['DELETE_RATIO','—','10%','30%'],['METADATA_SIZE_MB','—','50 MB','200 MB'],
    ['ORPHAN_FILES_PCT','—','10%','25%'],['FRESHNESS_RATIO','—','2×','5×'],
];
const rules = [
    ['H1','At most 3 files'],['H2','Evaluated partition size below 512 MB'],['H3','Fewer than 2 small files'],
    ['H4','Average file size at least 384 MB'],['U1','Over 75% small files'],['U2','Average file size below 128 MB'],
];
const insights = [
    ['IN-01','Small File Problem'],['IN-02','Critical Status'],['IN-03','Unpartitioned Table'],['IN-05','Low Health Score'],
    ['IN-06','Excessive Manifests'],['IN-07','Snapshot Accumulation'],['IN-08','High Delete Ratio'],['IN-10','Partition Skew'],
    ['IN-16','Orphan Files'],
];

export default function Reference({view}:{view:View}) {
    const {t}=useTranslation('home.v2');
    const policies = view==='policies';
    const findings = view==='insights';
    const data = policies ? thresholds : findings ? insights : rules;
    const names = policies ? ['Threshold','Default','Warning','Critical'] : ['ID',findings?'Finding':'Default condition'];
    return <Panel><details open={policies}>
        <summary>{findings ? t('lakehouse.insightReference','Insight reference') : t('lakehouse.reference','Documented defaults')}</summary>
        <Stack>
            <Muted>{findings ? t('lakehouse.insightHelp','Only detected findings appear in live results.') :
                t('lakehouse.referenceHelp','For reference only. Effective values and evaluation results come from the operations service.')}</Muted>
            <Scroll><Table data={data} size="sm" columns={names.map((name,index)=>({key:name,title:name,render:(row:string[])=>row[index] ?? '—'}))}/></Scroll>
            {!policies && !findings && <Muted>{t('lakehouse.weights','Score weights · File layout 35 · Snapshots and metadata 25 · Delete files 15 · Freshness 15 · Orphan files 10. A critical scoring signal caps the score at 25.')}</Muted>}
        </Stack>
    </details></Panel>;
}
