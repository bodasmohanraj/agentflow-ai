import {Workspace} from '../../src/components/Workspace'
import Records from '../../src/components/Records'
export default function Page(){return <Workspace title="Clients"><Records title="Clients" singular="Client" path="/agency/clients" description="Manage business profiles for your marketing workflows." nameKey="business_name" secondaryKey="industry" fields={[
 {key:'business_name',label:'Business name',required:true},{key:'industry',label:'Industry'},{key:'website',label:'Website'},{key:'brand_voice',label:'Brand voice'},{key:'business_description',label:'Business description',long:true},{key:'target_audience',label:'Target audience',long:true},{key:'competitors',label:'Competitors',long:true},{key:'marketing_goals',label:'Marketing goals',long:true}
]}/></Workspace>}
