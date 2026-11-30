import { mkdir } from "node:fs/promises";
import path from "node:path";
import { expect, test } from "playwright/test";
import type { ModelProfile, ModelProviderId, ModelSettings, ModelSettingsUpdate } from "../src/data/modelSettings";

const buildProfile = (id: string, provider: ModelProviderId, model: string, available = true): ModelProfile => ({
  id, provider, model, label: model, local: provider === "ollama", available, status: available ? "available" : "missing", version: id,
});
const profiles: ModelProfile[] = [
  buildProfile("local", "ollama", "fixture-local"), buildProfile("router", "openrouter", "fixture/hosted"),
  buildProfile("direct", "openai", "fixture-direct"), buildProfile("gone", "openai", "missing", false),
  {...buildProfile("decision","ollama","fixture-classifier"),role:"decision"},
  {...buildProfile("decision-next","ollama","fixture-classifier-small"),role:"decision"},
  {...buildProfile("hosted-decision","openrouter","fixture/manual-only",false),role:"decision",status:"manual_consent_required"},
  {...buildProfile("extract","ollama","fixture-extractor"),role:"extraction"},
  {...buildProfile("previous","openai","former-extractor"),role:"legacy",current_only:true},
];
const work = [["chat","Chat"],["schedules","Scheduled jobs"],["email_triage","Email triage"],["understanding_classification","Understanding classification"],["understanding_extraction","Document extraction"],["understanding_entities","Verified entity extraction"]] as const;
const caps = {triage:true,handled_state:true,graph_viz:false,dev_streams:false};
for (const mode of ["light","dark"] as const) test(`settings, Chat pins and scheduled defaults in ${mode} mode`, async ({context,page,baseURL}) => {
  if (!baseURL) throw new Error("Synthetic app origin required");
  const origin = new URL(baseURL).origin;
  await page.emulateMedia({colorScheme:mode});
  if (mode === "dark") await page.setViewportSize({width:390,height:844});
  await context.addInitScript((v) => localStorage.setItem("lucid-backend-origin",v),origin);
  let revision=2, global: string|null=null, conflict=false, createdChoice:string|undefined, credentialsConfigured=true;
  const overrides: Record<string,string|null>={understanding_extraction:"previous"};
  const roleDefaults: Record<string,string|null>={};
  const patches:ModelSettingsUpdate[]=[];
  let conversationProfile = "direct";
  const chatRequests:{profile_id?:string;conversation_id:string|null;message:string}[]=[];
  const scheduledChoices:string[]=[];
  const errors:string[]=[];
  page.on("pageerror",(e)=>errors.push(e.message));
  const settings=():ModelSettings=>({
    revision,global_profile_id:global??"local",global_overridden:global!==null,global_operator_profile_id:"local",profiles,
    providers:[{id:"ollama",label:"Ollama",local:true,configured:true},{id:"openrouter",label:"OpenRouter",local:false,configured:true},{id:"openai",label:"OpenAI",local:false,configured:credentialsConfigured}],
    roles:[{id:"decision",label:"Decision",profile_id:roleDefaults.decision??null,operator_profile_id:"decision",eligible_profile_ids:["decision","decision-next"]},{id:"extraction",label:"Extraction",profile_id:roleDefaults.extraction??null,operator_profile_id:"extract",eligible_profile_ids:["extract"]}],
    steps:work.map(([id,label])=>{
      const role=id==="understanding_classification"?"decision":["understanding_extraction","understanding_entities"].includes(id)?"extraction":"general";
      const base=role==="decision"?"decision":role==="extraction"?"extract":"local";
      const inactive=role==="extraction"&&overrides[id]==="previous";
      return {id,label,role,profile_id:overrides[id]??null,inactive_override:inactive,
        effective_profile_id:(!inactive && overrides[id]) || roleDefaults[role] || (role==="general"?global:null) || base,
        operator_profile_id:base,local_only:role!=="general",native:role==="decision",
        eligible_profile_ids:profiles.filter(p=>(p.role??"general")===role).map(p=>p.id)};
    }),
  });
  function chat() {
    const label=profiles.find(p=>p.id===conversationProfile)!;
    return { id:"thread",profile_id:label.id,model_label:label.provider+" · "+label.model,title:"Fixture conversation",status:"ready",created_at:"2026-01-01T00:00:00Z",updated_at:"2026-01-01T00:00:00Z",active_turn:null,
      messages:chatRequests.flatMap((c,i)=>[{id:"user-"+i,role:"user",content:c.message,status:"ready"},{id:"assistant-"+i,role:"assistant",content:"Fixture response "+(i+1),status:"ready"}])};
  }
  await context.route("**/*",async(route)=>{
    const req=route.request(),url=new URL(req.url());
    if(url.origin!==origin) return req.resourceType()==="stylesheet"?route.fulfill({contentType:"text/css",body:""}):route.abort();
    const endpoint=url.pathname;
    if(!endpoint.startsWith("/api/")) return route.continue();
    const json=(value:unknown)=>route.fulfill({json:value});
    if(endpoint==="/api/bootstrap") return json({product_name:"Lucid",backend_version:"0.1.1",api_version:"2026-06-16",capabilities:caps,supported_stream_kinds:["email"]});
    if(endpoint==="/api/capabilities") return json(caps);
    if(["/api/streams","/api/processing-queue","/api/intelligence/recent"].includes(endpoint))return json([]);
    if(endpoint==="/api/activity")return json({items:[],active:[],next_cursor:null,worker_status:"online",observed_at:"2026-01-01T00:00:00Z"});
    if(endpoint==="/api/inbox")return json({items:[],cursor:null});
    if(endpoint==="/api/model-settings"){
      if(req.method()==="PATCH"){
        const patch=req.postDataJSON() as ModelSettingsUpdate;
        expect(Object.keys(patch).sort().every(k=>["revision","global_profile_id","overrides","role_defaults"].includes(k))).toBe(true);
        if(conflict){conflict=false; revision++;return route.fulfill({status:409,json:{error:{code:"stale_revision",message:"Settings changed."}}});}
        expect(patch.revision).toBe(revision);patches.push(patch);revision++;
        if(patch.global_profile_id!==undefined)global=patch.global_profile_id;
        Object.assign(overrides,patch.overrides||{});Object.assign(roleDefaults,patch.role_defaults||{});
      }
      return json(settings());
    }
    if(endpoint==="/api/schedules/profiles")return json({items:profiles,default_profile_id:overrides.schedules??global??"local"});
    if(endpoint==="/api/schedules/sources")return json({items:[{id:"fixture",title:"Test mailbox",kind:"email",accounts:[],local_only:false,enabled:true}]});
    if(endpoint==="/api/schedules"&&req.method()==="GET")return json({items:[]});
    if(endpoint==="/api/schedules/runs")return json({items:[],next_cursor:null});
    if(endpoint==="/api/schedules/preview")return json({occurrences:["2026-11-29T12:00:00Z","2026-11-30T12:00:00Z","2026-12-01T12:00:00Z"]});
    if(endpoint==="/api/schedules/test"){
      const value=req.postDataJSON();scheduledChoices.push(value.profile_id);
      return json({id:"test",name:"Morning email brief",status:"queued",trigger:"test",scheduled_for:"2026-11-29T12:00:00Z",window_start:"2026-11-28T00:00:00Z",window_end:"2026-11-29T00:00:00Z",timezone:"UTC",profile_id:value.profile_id,attempt:1,coverage:{}});
    }
    if(endpoint==="/api/schedules/runs/test")return json({id:"test",name:"Morning email brief",status:"queued",trigger:"test",scheduled_for:"2026-11-29T12:00:00Z",window_start:"2026-11-28T00:00:00Z",window_end:"2026-11-29T00:00:00Z",timezone:"UTC",profile_id:scheduledChoices.at(-1),attempt:1,coverage:{}});
    if(endpoint==="/api/intelligence/chat/conversations/thread") return json(chat());
    if(endpoint==="/api/intelligence/chat/turns"){
      const body=req.postDataJSON();chatRequests.push(body);
      if(!body.conversation_id){createdChoice=body.profile_id;conversationProfile=createdChoice||overrides.chat||global||"local";}
      const c=chat();
      return json({turn:{id:"turn",event_sequence:1},conversation:c,user_message:c.messages.at(-2),assistant_message:c.messages.at(-1)});
    }
    if(endpoint==="/api/intelligence/chat/turns/turn/events"){
      const c=chat();return route.fulfill({contentType:"text/event-stream",body:"id: 2\nevent: message_completed\ndata: "+JSON.stringify({turn:{id:"turn",status:"succeeded",event_sequence:2},conversation:c,user_message:c.messages.at(-2),assistant_message:c.messages.at(-1)})+"\n\n"});
    }
    return route.fulfill({status:404,json:{error:{code:"fixture_missing",message:"Unknown fixture route"}}});
  });
  await page.goto("/settings?tab=models");
  const globalSelect=page.getByRole("combobox",{name:"Global model",exact:true});
  await expect(globalSelect).toBeVisible();
  await page.getByText("Configure providers on the backend").click();
  await expect(page.getByText("LLM_OPENAI_API_KEY",{exact:true})).toBeVisible();
  expect(await page.locator("input[type=password]").count()).toBe(0);
  await page.getByText("Configure providers on the backend").click();
  await expect(globalSelect.locator("option[value=decision]")).toHaveCount(0);
  await expect(page.getByRole("button",{name:"Change Chat"})).toBeHidden();
  const decision=page.getByRole("combobox",{name:"Decision model",exact:true});
  const extract=page.getByRole("combobox",{name:"Extraction model",exact:true});
  await expect(decision.locator("option[value=hosted-decision]")).toBeDisabled();
  await expect(decision.locator("option[value=hosted-decision]")).toContainText("Unavailable for automatic classification");
  await expect(extract.locator("option[value=router]")).toHaveCount(0);
  await decision.selectOption("decision-next");await extract.selectOption("extract");
  await page.getByRole("button",{name:"Save changes"}).click();
  await expect.poll(()=>roleDefaults).toMatchObject({decision:"decision-next",extraction:"extract"});
  await expect(page.getByText("Model settings saved.", {exact:true})).toBeVisible();
  await page.getByText("Advanced step overrides",{exact:true}).click();
  await expect(page.getByText("Verified entity extraction",{exact:true})).toHaveCount(1);
  await expect(page.getByText("Entity and relationship extraction",{exact:true})).toHaveCount(0);
  await expect(page.getByText(/Previous override.*former-extractor/)).toBeVisible();
  await page.getByRole("button",{name:"Change Document extraction"}).click();
  const legacy=page.getByRole("combobox",{name:"Document extraction model"});
  await expect(legacy.locator("option[value=previous]")).toHaveJSProperty("disabled",true);
  await legacy.selectOption(""); await decision.selectOption("");await extract.selectOption("");
  await page.getByRole("button",{name:"Save changes"}).click();await expect.poll(()=>overrides.understanding_extraction).toBeNull();
  await expect(page.getByText("Model settings saved.", {exact:true})).toBeVisible();
  await globalSelect.selectOption("router");
  await page.getByRole("button",{name:"Change Email triage"}).click();
  await page.getByRole("combobox",{name:"Email triage model"}).selectOption("local");
  await page.getByRole("button",{name:"Change Understanding classification"}).click();
  const classifier=page.getByRole("combobox",{name:"Understanding classification model"});
  await expect(classifier.locator("option[value=direct]")).toHaveCount(0);
  await expect(page.getByRole("button",{name:"Save changes"})).toBeDisabled();
  await page.getByRole("checkbox",{name:/Allow these hosted choices/}).focus();
  await page.keyboard.press("Space");
  await page.getByRole("button",{name:"Save changes"}).click();
  await expect(page.getByRole("status",{name:""}).filter({hasText:"Model settings saved."})).toBeVisible();
  expect(patches.at(-1)).toMatchObject({global_profile_id:"router",overrides:{email_triage:"local"}});
  await page.reload();await expect(globalSelect).toHaveValue("router");
  if(process.env.E2E_SCREENSHOT_DIR){await mkdir(process.env.E2E_SCREENSHOT_DIR,{recursive:true});await page.getByRole("region",{name:"Provider connections"}).screenshot({path:path.join(process.env.E2E_SCREENSHOT_DIR,`model-providers-${mode}.png`)});}
  conflict=true;await globalSelect.selectOption("local");await page.getByRole("button",{name:"Save changes"}).click();
  await expect(page.getByRole("alert")).toContainText("changed elsewhere");
  await page.getByRole("button",{name:"Reload saved settings"}).click();await expect(globalSelect).toHaveValue("router");
  await page.getByText("Advanced step overrides",{exact:true}).click();
  await page.getByRole("button",{name:"Change Email triage"}).click();await page.getByRole("combobox",{name:"Email triage model"}).selectOption("");
  await page.getByRole("checkbox",{name:/Allow these hosted choices/}).check();
  await page.getByRole("button",{name:"Save changes"}).click();await expect.poll(()=>overrides.email_triage).toBeNull();await expect(page.getByText("Model settings saved.", {exact:true})).toBeVisible();
  await globalSelect.selectOption("");await page.getByRole("button",{name:"Save changes"}).click();await expect.poll(()=>global).toBeNull();
  credentialsConfigured=false;await page.getByRole("button",{name:"Refresh catalog"}).click();await expect(page.getByRole("region",{name:"Provider connections"})).toContainText("Not configured");
  credentialsConfigured=true;
  await page.goto("/intelligence?mode=chat");
  const pick=page.getByRole("combobox",{name:"Chat model",exact:true});
  await pick.selectOption("direct");await expect(page.getByText(/Messages and eligible source excerpts/)).toBeVisible();
  await page.getByPlaceholder("Message your corpus…").fill("Start a fixture conversation");await page.getByRole("button",{name:"Send",exact:true}).click();
  await expect(page.getByText("Fixture response 1",{exact:true})).toBeVisible();
  expect(createdChoice).toBe("direct");await expect(pick).toHaveCount(0);await expect(page.getByText(/Conversation model · openai · fixture-direct/)).toBeVisible();
  await page.getByPlaceholder("Message your corpus…").fill("Continue the same conversation");await page.getByPlaceholder("Message your corpus…").press("Enter");
  await expect(page.getByText("Fixture response 2",{exact:true})).toBeVisible();
  expect(chatRequests[1]).toEqual({conversation_id:"thread",message:"Continue the same conversation"});
  await page.getByRole("button",{name:"New chat",exact:true}).click();await expect(pick).toHaveValue("");
  await page.goto("/settings?tab=schedules&scheduleView=new");
  await page.getByRole("button",{name:"Morning email brief",exact:true}).click();
  const schedulePick=page.getByRole("combobox",{name:"Model profile",exact:true});
  await expect(schedulePick).toHaveValue("default");
  await page.getByRole("button",{name:"Test run",exact:true}).click();
  await expect.poll(()=>scheduledChoices).toEqual(["default"]);
  await schedulePick.selectOption("router");await page.getByLabel(/Allow this hosted model/).check();
  await page.getByRole("button",{name:"Test run",exact:true}).click();await expect.poll(()=>scheduledChoices).toEqual(["default","router"]);
  expect(errors).toEqual([]);expect(await page.locator("vite-error-overlay").count()).toBe(0);
});
