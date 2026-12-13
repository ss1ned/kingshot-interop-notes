local sp=require "sproto"
local function read(path)
    local file=assert(io.open(path,"rb"))
    local data=file:read("a")
    file:close()
    return data
end
local client=sp.parse(read(arg[2])):host("package")
local send=client:attach(sp.parse(read(arg[1])))
local requests={}
local function req(name,body)
    local i=#requests+1
    requests[i]=send("req_"..name,body,i)
end
local function point(x,y) return {x=x,y=y} end
local function viewport(n)
    local box={startpoint=point(0,0),endpoint=point(31,31),kid=1}
    req("world_map_info",{args={box},session=n,fulldata=true,lod=1})
end
local function move(t,x,y,n,h)
    req("world_march",{type=t,endpoint=point(x,y),
        formation={hero_id=h and {[1]=h} or {},soldier={[10100]=n}}})
end
req("loaddata")
req("recruit_hero",{id=50000})
req("barrack_train_soldier",{soldier_id=10100,soldier_num=30,immediate=true})
req("barrack_recruit_soldier",{arr_bid={321}})
viewport(77)
req("world_map_search",{mapobj_type=3,level_min=1,level_max=1})
req("world_mapobj",{kid=1,point=point(17,17)})
req("world_general_data",{kid=1})
req("world_resource_info",{point=point(15,16),kid=1})
move(3,17,17,20,50000)
viewport(78)
req("heartbeat")
req("hospital_heal_soldier",{soldiers={[10100]=1},immediate=false})
req("hospital_cancel_heal")
req("hospital_heal_soldier",{soldiers={[10100]=2},immediate=false})
req("heartbeat")
move(4,15,16,10)
req("heartbeat")
move(3,26,16,5)
req("world_march_recall",{id=3,itemid=0})
req("heartbeat")
req("loaddata")
if arg[3]=="generate" then
    local file=assert(io.open(arg[4],"wb"))
    for _,pkt in ipairs(requests) do file:write(string.pack(">s2",pkt)) end
    file:close()
    return
end
local data,pos,frames=read(arg[3]),1,0
local answers,events={},{}
while pos<=#data do
    local packet
    packet,pos=string.unpack(">s2",data,pos)
    local kind,key,body=client:dispatch(packet)
    frames=frames+1
    if kind=="RESPONSE" then
        assert(not answers[key] and (body.code==0 or body.time),"response "..key)
        answers[key]=body
    else
        events[key]=events[key] or {}
        table.insert(events[key],body)
    end
end
assert(#answers==22 and frames==118)
local region=events.notify_world_mapobjs[1]
assert(region.session==77 and region.end_flag and #region.datalist==43)
local kinds={0,0,0}
for _,o in ipairs(region.datalist) do kinds[o.type]=kinds[o.type]+1 end
assert(kinds[1]==1 and kinds[2]==32 and kinds[3]==10)
assert(answers[6].point.x==17 and answers[7].mapobj.map_monster.id==7100001)
assert(answers[8].citys[1].point.y==16 and answers[9].res_count==100)
local attack=answers[10].march_info
assert(attack.squad_list.soldier[10100].count==20 and attack.squad_list.hero_id[1]==50000)
assert(attack.move_endpoint.x==17 and attack.atk_monster.monster_id==7100001)
assert(events.notify_world_marchs[2].datalist[1].id==attack.id)
assert(events.notify_world_march_update[1].change.battleresult==1)
assert(events.notify_hospital_wound_soldiers[1].wound_soldiers[10100]==2)
assert(answers[13].heal_data.soldiers[10100]==1 and answers[14].wound_soldiers[10100]==2)
assert(answers[15].heal_data.total_time==6 and events.notify_hospital_heal_finish[1].soldiers[10100]==2)
assert(answers[17].march_info.collect_resource.refresh_id==1250201)
assert(events.notify_world_march_return_result[3].res==3)
assert(events.notify_soldier_init[2].soldier[10100]==30)
assert(events.notify_produced_resource_init[2].data[103].count==125)
assert(not next(events.notify_hospital_init[2].wound_soldiers))
assert(events.notify_shelter_info[2].building_info[324].base.lv==1)
print("PASS: 22 commands, 118 messages, 43 map objects, PvE, clinic, harvest, recall")
