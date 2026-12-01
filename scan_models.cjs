// Read-only geometry audit using the pinned OSG reader installed by setup_osgb.py.
// LOD/PagedLOD layouts checked against official OpenSceneGraph serializers.
const fs=require('fs'),path=require('path'),crypto=require('crypto');
const B=path.join(process.env.FF_OSG_DEPENDENCY || path.join(__dirname,'.dependencies/osg-serializer-js'),'Source');
const Input=require(B+'/Input/InputStream'),Binary=require(B+'/Input/BinaryStreamOperator');
const Wrapper=require(B+'/Serializer/ObjectWrapper'),Manager=require(B+'/Serializer/ObjectWrapperManager');
const User=require(B+'/Serializer/UserSerializer'),Enum=require(B+'/Serializer/EnumSerializer');
const Prop=require(B+'/Serializer/PropByValSerializer'),Group=require(B+'/OsgTypes/Group');
require(B+'/Common/Log').setLogOff();
function ensure(ok,msg){if(!ok)throw Error(msg)}
function br(s,fn){s.readBeginBracket();const a=fn();s.readEndBracket();return a}
let lod=new Wrapper('osg::LOD',['osg::Object','osg::Node','osg::LOD'],Group);
lod.addSerializer(new Enum('CenterMode',{A:0,B:1,C:2},0));
lod.addSerializer(new User('UserCenter',(s,o)=>{o.Center=s.readVectorOfType(3,'Double');o.Radius=s.inputOperator.readDouble()}));
lod.addSerializer(new Enum('RangeMode',{A:0,B:1},0));
lod.addSerializer(new User('RangeList',(s,o)=>{let n=s.inputOperator.readUInt();o.Ranges=br(s,()=>Array.from({length:n},()=>[s.inputOperator.readFloat(),s.inputOperator.readFloat()]))}));
Manager.addWrapper(lod);
let paged=new Wrapper('osg::PagedLOD',['osg::Object','osg::Node','osg::LOD','osg::PagedLOD'],Group);
paged.addSerializer(new User('DatabasePath',(s,o)=>{o.DatabasePath=s.inputOperator.readBool()?s.inputOperator.readString():''}));
paged.addSerializer(new Prop('UInt','NumChildrenThatCannotBeExpired',0));
paged.addSerializer(new Prop('Bool','DisableExternalChildrenPaging',false));
paged.addSerializer(new User('RangeDataList',(s,o)=>{
 let n=s.inputOperator.readUInt();o.FileNames=br(s,()=>Array.from({length:n},()=>s.inputOperator.readString()));
 n=s.inputOperator.readUInt();br(s,()=>{for(let i=0;i<n;i++){s.inputOperator.readFloat();s.inputOperator.readFloat()}});
}));
paged.addSerializer(new User('Children',(s,o)=>{const n=s.inputOperator.readUInt();if(n)o.Children=br(s,()=>Array.from({length:n},()=>s.readObject()))}));
Manager.addWrapper(paged);

// Count array entries without allocating millions of vectors or indices.
const strides=[1,1,2,2,4,4,4,8,2,3,4,4,4,6,8,8,12,16,16,24,32,2,3,4,6,8,8,12,16,8,12,16,8,8];
Input.prototype.readArray=function(){
 const io=this.inputOperator,id=io.readUInt();if(this._arrayMap[id])return this._arrayMap[id];
 const type=io.readInt(),n=io.readInt();ensure(n>=0&&strides[type],'Invalid array');
 this.readBeginBracket();io._position+=n*strides[type];ensure(io._position<=io._buffer.length,'Array exceeds file');this.readEndBracket();
 return this._arrayMap[id]={length:n,arrayType:type};
};
Input.prototype.readPrimitiveSet=function(){
 const io=this.inputOperator,type=io.readInt(),mode=io.readInt(),instances=io.version>96?io.readUInt():0;
 let n,lengths;
 if(type===50){io.readInt();n=io.readInt()}
 else if(type===51){io.readInt();let size=io.readUInt();lengths=br(this,()=>Array.from({length:size},()=>io.readInt()));n=lengths.reduce((a,b)=>a+b,0)}
 else {ensure([52,53,54].includes(type),'Unsupported primitive '+type);n=io.readUInt();this.readBeginBracket();io._position+=n*({52:1,53:2,54:4}[type]);ensure(io._position<=io._buffer.length,'Indices exceed file');this.readEndBracket()}
 return {value:mode,count:n,lengths,numInstances:instances};
};

function jpegDims(b){
 ensure(b[0]===255&&b[1]===216,'Invalid JPEG');let p=2;
 while(p<b.length-8){
  ensure(b[p]===255,'Invalid JPEG marker');while(b[p]===255)p++;let m=b[p++];
  if(m===217||m===218)break;if(m===1||(m>=208&&m<=215))continue;
  let n=b.readUInt16BE(p);ensure(n>=2&&p+n<=b.length,'Invalid JPEG segment');
  if([192,193,194,195,197,198,199,201,202,203,205,206,207].includes(m))return [b.readUInt16BE(p+5),b.readUInt16BE(p+3)];
  p+=n;
 }throw Error('No JPEG dimensions');
}
function jpegTextures(b,start=0,end=b.length){
 let result=[],p=start;
 while((p=b.indexOf(Buffer.from([255,216,255]),p))>=0&&p<end){
  if(p<4){p+=3;continue}let n=b.readUInt32LE(p-4);
  if(n<4||p+n>end||b[p+n-2]!==255||b[p+n-1]!==217){p+=3;continue}
  const data=b.subarray(p,p+n),dims=jpegDims(data);
  result.push({key:p,width:dims[0],height:dims[1],bytes:n,sha256:crypto.createHash('sha256').update(data).digest('hex')});p+=n;
 }return result;
}
const oldObj=Input.prototype.readObject;
Input.prototype.readObject=function(obj){
 const io=this.inputOperator,p=io._position;
 if(io.supportBinaryBrackets){
  const n=io.readString();
  if(n==='osg::StateSet'){
   const begin=io._position,len=io.readUInt(),id=io.readUInt();
   ensure(begin+len<=io._buffer.length,'Invalid StateSet block');
   const v=this._identifierMap[id]||{Type:'StateSet',TextureAudit:jpegTextures(io._buffer,io._position,begin+len)};
   this._identifierMap[id]=v;io._position=begin+len;return v;
  }io._position=p;
 }return oldObj.call(this,obj);
};
const oldImage=Input.prototype.readImage;
Input.prototype.readImage=function(...args){const io=this.inputOperator,p=io._position;if(io.version>94)io.readString();const id=io.readUInt();io._position=p;oldImage.apply(this,args);return this._identifierMap[id]};

function geometryCounts(g){
 let triangles=0,points=0,lines=0;
 for(const p of g.PrimitiveSetList||[]){
  const ns=p.lengths||[p.count??p.data?.length];
  for(const n of ns){
   switch(p.value){case 0:points+=n;break;case 1:lines+=n/2;break;case 2:lines+=n;break;case 3:lines+=Math.max(n-1,0);break;
   case 4:ensure(n%3===0,'Nonintegral triangle count');triangles+=n/3;break;case 5:case 6:case 9:triangles+=Math.max(n-2,0);break;
   case 7:ensure(n%4===0,'Invalid quads');triangles+=n/2;break;case 8:triangles+=Math.max(n-2,0);break;default:throw Error('Unsupported GL mode '+p.value)}
  }
 }
 return {vertices:g.VertexArray?.length||0,triangles,points,lines};
}
function parse(b){
 ensure(b.readUInt32LE(0)===0x6c910ea1&&b.readUInt32LE(4)===0x1afb4545,'Not OSGB');
 const io=new Binary(b,8);const type=io.readUInt();io.version=io.readUInt();const attr=io.readUInt();
 ensure(type===1&&!(attr&1),'Unsupported header');io.supportBinaryBrackets=!!(attr&4);ensure(io.readString()==='0','Compressed file');
 const inp=new Input(io),tree=inp.readObject();ensure(io._position===b.length,'Parser stopped early '+io._position+'/'+b.length);
 const geometries=Object.values(inp._identifierMap).filter(o=>o.Type==='osg::Geometry');
 const all={vertices:0,triangles:0,points:0,lines:0};
 for(const g of geometries){let c=geometryCounts(g);for(const k in all)all[k]+=c[k]}
 const refs=[];const leaves=[],seen=new Set();
 function walk(n,refined=false){if(!n||seen.has(n))return;seen.add(n);
  const ext=(n.FileNames||[]).filter(s=>s.toLowerCase().endsWith('.osgb'));refs.push(...ext);
  if(n.Type==='osg::Geometry'){if(!refined)leaves.push(n);return}
  for(const c of n.Children||[])walk(c,refined||ext.length>0);
 }walk(tree);
 const finest={vertices:0,triangles:0,points:0,lines:0};for(const g of leaves){let c=geometryCounts(g);for(const k in finest)finest[k]+=c[k]}
 const textures=jpegTextures(b);let leafTextures=[];
 if(leaves.length){
  // In these tiled exports a single embedded map is shared by that file's meshes.
  // Multi-image mixed-LOD files require explicit StateSet association.
  if(textures.length===1||leaves.length===geometries.length)leafTextures=textures;
  else {
   for(const g of leaves){
    if(g.StateSet?.TextureAudit)leafTextures.push(...g.StateSet.TextureAudit);
    else for(const a of g.StateSet?.TextureAttributeList||[]){const im=a.value?.StateAttribute?.Image;if(im?.Data){const h=crypto.createHash('sha256').update(im.Data).digest('hex');leafTextures.push(...textures.filter(t=>t.sha256===h))}}
   }
   leafTextures=[...new Map(leafTextures.map(t=>[t.key,t])).values()];ensure(leafTextures.length>0,'Missing leaf texture association');
  }
 }
 return {version:io.version,geometryCount:geometries.length,leafGeometryCount:leaves.length,all,finest,refs:[...new Set(refs)],textures,leafTextures};
}

function collect(root){const out=[];function visit(p){for(const e of fs.readdirSync(p,{withFileTypes:true})){if(e.name.startsWith('._'))continue;const f=path.join(p,e.name);if(e.isDirectory())visit(f);else out.push(f)}}visit(root);return out}
function add(sum,item){for(const k of ['vertices','triangles','points','lines'])sum[k]+=item[k]}
async function main(){
 const group=process.argv[2],root=path.resolve(process.argv[3]),output=path.resolve(process.argv[4]),start=Date.now();
 const files=collect(root),osgbs=files.filter(f=>f.toLowerCase().endsWith('.osgb'));
 ensure(osgbs.length>0,'No OSGB meshes found');
 const summary={group,root,fileCount:files.length,osgbCount:osgbs.length,bytes:files.reduce((a,f)=>a+fs.statSync(f).size,0),parsed:0,failures:[],
  all:{vertices:0,triangles:0,points:0,lines:0,textures:0},finest:{vertices:0,triangles:0,points:0,lines:0,textures:0},versions:{},textureSizes:{},finestTextureSizes:{},missingReferences:[],rootCount:0,leafFileCount:0};
 const references=new Set(),inventory=new Set(osgbs),hashes=new Set(),leafHashes=new Set();
 const stream=fs.createWriteStream(path.join(output,group+'_files.jsonl'));
 for(const f of osgbs){
  try{
   const s=parse(fs.readFileSync(f));summary.parsed++;summary.versions[s.version]=(summary.versions[s.version]||0)+1;
   add(summary.all,s.all);add(summary.finest,s.finest);summary.all.textures+=s.textures.length;summary.finest.textures+=s.leafTextures.length;
   if(!s.refs.length)summary.leafFileCount++;
   for(const t of s.textures){let k=t.width+'x'+t.height;summary.textureSizes[k]=(summary.textureSizes[k]||0)+1;hashes.add(t.sha256)}
   for(const t of s.leafTextures){let k=t.width+'x'+t.height;summary.finestTextureSizes[k]=(summary.finestTextureSizes[k]||0)+1;leafHashes.add(t.sha256)}
   for(const ref of s.refs){let target=path.resolve(path.dirname(f),ref);references.add(target);if(!inventory.has(target))summary.missingReferences.push({file:f,ref})}
   stream.write(JSON.stringify({file:path.relative(root,f),bytes:fs.statSync(f).size,...s})+'\n');
  }catch(e){summary.failures.push({file:f,error:e.stack||String(e)});if(summary.failures.length<4)console.log('FAIL',f,String(e))}
  if((summary.parsed+summary.failures.length)%5000===0)console.log(group,summary.parsed,'files parsed');
 }
 await new Promise(r=>stream.end(r));summary.rootCount=osgbs.filter(f=>!references.has(f)).length;summary.uniqueTexturePayloads=hashes.size;summary.finestUniqueTexturePayloads=leafHashes.size;summary.elapsedSeconds=(Date.now()-start)/1000;
 delete summary.root;
 fs.writeFileSync(path.join(output,group+'_summary.json'),JSON.stringify(summary,null,2));
 ensure(!summary.failures.length&&!summary.missingReferences.length,'Incomplete OSGB scan; see summary');
}
if(require.main===module)main().catch(e=>{console.error(e);process.exitCode=1});
module.exports={parse,jpegDims};
