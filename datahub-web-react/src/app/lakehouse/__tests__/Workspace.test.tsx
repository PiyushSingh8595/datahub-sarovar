import { MockedProvider } from '@apollo/client/testing';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import React from 'react';
import { afterEach, expect, it, vi } from 'vitest';

import TestPageContainer from '@utils/test-utils/TestPageContainer';

import { safeMarkdown } from '../AnalysisPanel';
import Workspace from '../Workspace';
import type { View } from '../views';

function show(view:View) {
    return render(<MockedProvider><TestPageContainer><Workspace view={view}/></TestPageContainer></MockedProvider>);
}

afterEach(()=>vi.unstubAllGlobals());

it('renders the loading state and lets a user retry a failed read',async()=>{
    let finish: (value:Response)=>void = ()=>{};
    const fetcher=vi.fn().mockImplementationOnce(()=>new Promise<Response>(resolve=>{finish=resolve;}))
        .mockResolvedValueOnce(Response.json({rows:[],total:0}));
    vi.stubGlobal('fetch',fetcher);
    show('tables');
    expect(screen.getByText(/Loading observations/)).toBeInTheDocument();
    finish(new Response('',{status:503}));
    expect(await screen.findByRole('alert')).toHaveTextContent(/not configured/);
    fireEvent.click(screen.getByText('Retry'));
    expect(await screen.findByText(/No observations matched/)).toBeInTheDocument();
});

it('filters server-side and returns to page one',async()=>{
    const fetcher=vi.fn().mockImplementation(()=>Promise.resolve(Response.json({rows:[{dataset:'events',score:0,status:'UNKNOWN'}],total:22})));
    vi.stubGlobal('fetch',fetcher);
    show('tables');
    expect(await screen.findByText('events')).toBeInTheDocument();
    fireEvent.click(screen.getByText('2'));
    await waitFor(()=>expect(JSON.parse(fetcher.mock.calls.at(-1)?.[1].body).offset).toBe(20));
    fireEvent.click(screen.getByText('Filters'));
    fireEvent.change(screen.getByLabelText('Domain'),{target:{value:'example'}});
    fireEvent.click(screen.getByText('Apply filters'));
    await waitFor(()=>expect(JSON.parse(fetcher.mock.calls.at(-1)?.[1].body)).toMatchObject({offset:0,filters:{domain:'example'}}));
});

it('only edits permitted settings and submits the original version with the validated values',async()=>{
    const policy={kind:'threshold',id:'TARGET_MB',active:true,version:'r1',parameters:[{key:'size',label:'Size',unit:'MB',value:512,minimum:1}]};
    const fetcher=vi.fn().mockImplementation(()=>Promise.resolve(Response.json({rows:[],total:0,policies:[{...policy,editable:true},{...policy,id:'locked'}]})));
    vi.stubGlobal('fetch',fetcher);
    show('policies');
    fireEvent.click(await screen.findByText('Edit'));
    fireEvent.change(screen.getByRole('spinbutton'),{target:{value:'256'}});
    fireEvent.click(screen.getByText('Cancel'));
    fireEvent.click(screen.getByText('Edit'));
    expect(screen.getByRole('spinbutton')).toHaveValue(512);
    fireEvent.change(screen.getByRole('spinbutton'),{target:{value:'384'}});
    fetcher.mockResolvedValueOnce(new Response('',{status:409}));
    fireEvent.click(screen.getByText('Save changes'));
    expect(await screen.findByRole('alert')).toHaveTextContent(/changed/);
    expect(JSON.parse(fetcher.mock.calls.at(-1)?.[1].body)).toMatchObject({version:'r1',values:{size:384}});
});

it('allows readable analysis formatting while removing external or executable content',()=>{
    const html = safeMarkdown('**Evidence** ![leak](https://example.org/a) <script>alert(1)</script> [run](javascript:alert(1))');
    expect(html).toContain('<strong>Evidence</strong>');
    expect(html).not.toMatch(/<script|<img|href|javascript:/);
});
