local sp = require "sproto"
local function read(path)
    local file=assert(io.open(path,"rb"))
    local data=file:read("a")
    file:close()
    return data
end
local client=sp.parse(read(arg[2])):host("package")
local send=client:attach(sp.parse(read(arg[1])))
local requests={}
local function cmd(name,args)
    local i=#requests+1
    requests[i]=send("req_"..name,args,i)
end
cmd("loaddata")
cmd("mail_type_info",{})
cmd("arena_report")
cmd("shop_info_array",{arr_id={1,2,7}})
cmd("mail_cover_list",{first_type=10,beginidx=1,endidx=20})
cmd("shop_info",{shop_id=7})
cmd("heartbeat")
cmd("upgrade_building",{bid=301,use_diamond=false,qid=1})
cmd("loaddata")
cmd("shop_info_array",{arr_id={7,2,1}})
cmd("arena_report")
cmd("mail_type_info",{})
cmd("heartbeat")
if arg[3]=="generate" then
    local f=assert(io.open(arg[4],"wb"))
    for _,p in ipairs(requests) do f:write(string.pack(">s2",p)) end
    f:close()
    return
end
local data,pos,count=read(arg[3]),1,0
local responses,mail,towns,balances,upgrades=0,0,0,0,0
local reports,stock,logins=0,0,0
local player,vip,loads=0,0,0
while pos<=#data do
    local p
    p,pos=string.unpack(">s2",data,pos)
    local kind,key,body=client:dispatch(p)
    count=count+1
    if kind=="RESPONSE" then
        responses=responses+1
        assert(key==responses)
        if key==7 or key==13 then assert(body.time>0) else assert(body.code==0) end
        if key==1 or key==9 then
            -- OnLoadDataRes can read these controllers immediately at completion.
            loads=loads+1
            assert(logins==loads and player==loads and vip==loads and towns==loads)
            assert(reports==loads and stock==loads and balances==loads)
        end
        if key==3 or key==11 then assert(not next(body.reports)) end
        if key==4 or key==10 then
            for _,id in ipairs({1,2,7}) do
                local row=body.map_info[id]
                assert(row.id==id and not next(row.goods) and row.refresh_times==0)
            end
        end
        if key==5 then assert(not next(body.coverlist)) end
        if key==6 then assert(body.info.id==7 and not next(body.info.goods)) end
    elseif key=="notify_game_init" then
        assert(logins==loads)
        logins=logins+1
        if arg[4]=="return" then
            assert(body.logout_ts==(logins==1 and 0 or 1800000000))
            assert(body.servertime==(logins==1 and 1800000000 or 1800000045))
        end
    elseif key=="notify_base_info" then
        assert(player==loads and logins==loads+1)
        assert(body.uid==1 and body.kid==1 and body.lv==1 and body.nickName=="Offline")
        player=player+1
    elseif key=="notify_vip_info" then
        assert(vip==loads and logins==loads+1)
        assert(body.vip_lv==0 and body.vip_active_endtime==0)
        vip=vip+1
    elseif key=="notify_offline_info" then
        reports=reports+1
        assert(body.dead_count==0 and body.law_point==0 and body.offline_len>=0)
        if arg[4]=="return" then
            if reports==1 then
                assert(body.offline_len==0 and not next(body.items))
            else
                assert(body.offline_len==45)
                local distinct=0
                for id,item in pairs(body.items) do
                    assert(id>=102 and id<=105 and item.id==id and item.count==45)
                    distinct=distinct+1
                end
                assert(distinct==4)
            end
        end
    elseif key=="notify_produced_resource_init" then
        stock=stock+1
        if arg[4]=="return" then
            for id=102,105 do assert(body.data[id].count==(stock==1 and 0 or 45)) end
        end
    elseif key=="notify_mail_type_info_syn" then
        mail=mail+1
        assert(responses==(mail==1 and 2 or 12))
        assert(not next(body.del_mail_lst) and #body.infolist==2)
        for i,item in ipairs(body.infolist) do
            assert(item.type==(i==1 and 10 or 50))
            assert(item.num==0 and item.un_readnum==0 and item.can_get_attach==0)
        end
    elseif key=="notify_shelter_info" then
        towns=towns+1
        assert(body.building_info[301].base.lv==towns)
    elseif key=="notify_resource_init" then
        balances=balances+1
        assert(#body.data==5)
        for _,item in ipairs(body.data) do assert(item.count==999999999) end
    elseif key=="notify_building_upgrade_finish" then
        upgrades=upgrades+1
        assert(body.bid==301 and body.lv==2)
    end
end
assert(loads==2 and logins==2 and reports==2 and stock==2)
if arg[4]=="return" then print("PASS: verified 45s away, four production deltas and five stable balances") end
assert(count==90 and responses==13 and mail==2 and towns==2 and balances==2 and upgrades==1)
print("PASS: 13 entry requests and 90 messages, mail, arena, shop, heartbeat and persistent city")
