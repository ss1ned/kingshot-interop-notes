local sp = require "sproto"
local function read(path)
    local file = assert(io.open(path,"rb"))
    local data = file:read("a")
    file:close()
    return data
end
local client = sp.parse(read(arg[2])):host("package")
local send = client:attach(sp.parse(read(arg[1])))
local packets = {}
local function cmd(name,args)
    local i=#packets+1
    packets[i]=send("req_"..name,args,i)
end
cmd("loaddata")
cmd("player_check_name",{name="Север"})
cmd("player_modify_name",{name="Север",use_diamond=false})
cmd("player_modify_image",{id=1002})
cmd("player_set_init_kid_show",{init_kid_show=true})
cmd("alliance_check_name",{name="Haven"})
cmd("alliance_check_abbr",{abbr="ICE"})
cmd("alliance_create",{name="Haven",flag=1,flag_bg=1,manifesto="Local",language=1,public=false})
cmd("alliance_modify_abbr",{abbr="ICE"})
cmd("alliance_modify_name",{name="Home"})
cmd("alliance_modify_notice",{notice="Hello",open_like=false,top=false,star=false})
cmd("alliance_modify_manifesto",{manifesto="Solo"})
cmd("alliance_members",{aid=1,kid=1})
cmd("alliance_init_data")
cmd("alliance_detail_info",{aid=1,kid=1})
cmd("alliance_power")
cmd("alliance_online_info")
cmd("alliance_members_power_rank")
cmd("alliance_help_all")
cmd("alliance_search_init",{language=1})
cmd("player_detail_info",{uid=1})
cmd("player_info_by_name",{name="Север",kid=1})
for n=1,5 do cmd("upgrade_building",{bid=301,use_diamond=false,qid=1}) end
cmd("get_dailyquest_award",{questid=1320000})
cmd("get_all_dailyquest_award",{quest_ids={1320010,1320011}})
cmd("get_dailyquest_award",{questid=1320000})
cmd("get_growthquest_award",{questid=1330001})
cmd("get_growthquest_award",{questid=1330001})
cmd("loaddata")
if arg[3]=="generate" then
    local f=assert(io.open(arg[4],"wb"))
    for _,p in ipairs(packets) do f:write(string.pack(">s2",p)) end
    f:close()
    return
end
local data,pos,count=read(arg[3]),1,0
local results,last={},{}
while pos<=#data do
    local p
    p,pos=string.unpack(">s2",data,pos)
    local kind,key,body=client:dispatch(p)
    count=count+1
    if kind=="RESPONSE" then
        assert(not results[key] and body.code==((key==30 or key==32) and 1 or 0),key)
        results[key]=body
    else
        last[key]=body
    end
end
assert(#results==33 and last.notify_base_info.nickName=="Север")
assert(results[3].result.nickName=="Север" and results[4].result.image==1002)
assert(last.notify_base_info.image==1002 and last.notify_base_info.init_kid_show)
assert(results[8].alliance.name=="Haven" and results[8].player.rank==5)
assert(results[9].setting.abbr_count==1 and results[10].setting.name_count==1)
assert(results[13].members[1].rank==5 and results[14].player.aid==1)
assert(results[15].alliance.notice=="Hello" and results[16].power>0)
assert(results[17].online==1 and results[18].list[1].value==results[16].power)
assert(results[19].count==0 and results[20].alliances[1].manifesto=="Solo")
assert(results[21].result.alliance.abbr=="ICE" and results[22].result.uid==1)
assert(last.notify_alliance_init.alliance.name=="Home")
assert(last.notify_alliance_init.alliance.power==last.notify_base_info.power)
assert(last.notify_alliance_member_pos_info.member_list[1].is_leader)
assert(results[28].integral==10 and results[29].integral==30)
assert(last.notify_dailyquests.integral==30 and last.notify_dailyquests.finishs[1320011])
assert(last.notify_growthquests.finishs[1330001] and last.notify_backpack_init.data[1].count==4)
print(("PASS: community, %d requests, %d frames, restored UTF-8 profile and rewards"):format(#results,count))
