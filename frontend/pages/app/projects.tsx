import {Workspace} from '../../src/components/Workspace'
import Records from '../../src/components/Records'
export default function Page(){return <Workspace title="Projects"><Records title="Projects" singular="Project" path="/agency/projects" description="Plan and track client projects from start to finish." nameKey="name" secondaryKey="description" needsClient allowDelete fields={[
 {key:'name',label:'Project name',required:true},{key:'status',label:'Status',options:['planned','active','paused','completed'],defaultValue:'planned'},{key:'description',label:'Description',long:true}
]}/></Workspace>}
