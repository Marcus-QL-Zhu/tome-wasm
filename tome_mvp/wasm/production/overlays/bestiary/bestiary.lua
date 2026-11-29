-- Standalone encounter prototypes. The index is generated from native lists.
local M = {}
local index = require 'bestiary_index'
local groups = require 'bestiary_groups'
local json = require 'json_validate'
local policy = require 'content_policy'
local NPC = require 'mod.class.NPC'
local prototypes = {}
local addon_bases={['ashes-urhrok/aquatic-demon']='aquatic_demon', ['orcs/horror']='horror',
 ['orcs/plant-add']='plant', ['orcs/snake-add']='snake'}

local function load_source(source)
 local kind, name = source:match('^([^/]+)/(.+)$')
 if kind == 'file' then return NPC:loadList('/data/general/npcs/'..name..'.lua') end
 if kind == 'orcs' or kind == 'ashes-urhrok' then
  local target='/data-'..kind..'/general/npcs/'..name..'.lua'
  local base=addon_bases[source]
  return NPC:loadList(base and {'/data/general/npcs/'..base..'.lua',target} or target)
 end
 if kind == 'zone' then
  return require('formal_factory').load_zone(require('mod.class.Zone'),name,true).npc_list
 end
 error('unknown bestiary source')
end

local form_talents = {
 golem={T_KNOCKBACK=2,T_WEAPON_COMBAT=2},
 ['thought-warrior']={T_RUSH=2,T_DEATH_DANCE=2,T_WEAPON_COMBAT=2},
 ['thought-defender']={T_SHIELD_PUMMEL=2,T_STUN=1,T_WEAPON_COMBAT=2},
 ['thought-archer']={T_SHOOT=1,T_STEADY_SHOT=2,T_WEAPON_COMBAT=2},
 ['risen-ghoul']={T_GHOUL_LEAP=2,T_GNAW=2}, ['war-hound']={T_BITE=2,T_RUSH=2},
 turtle={T_SHELL_SHIELD=2}, spider={T_SPIDER_WEB=2,T_POISON_BITE=2},
 hydra={T_POISON_BREATH=2,T_LIGHTNING_BREATH=2,T_ACID_BREATH=2},
 rimebark={T_FREEZE=2,T_ICE_STORM=2}, ['bloated-ooze']={T_OOZE_SPIT=2}, ['mucus-ooze']={T_SLIME_SPIT=2},
 ['void-shard']={T_DARKNESS=2}, yeek={T_MINDLASH=2,T_TELEKINETIC_SMASH=2},
 assassin={T_DUAL_STRIKE=2,T_DIRTY_FIGHTING=2}, bladestorm={T_WHIRLWIND=2}, terror={T_HATEFUL_WHISPER=2},
}

local function standalone_form(row)
 local form=row.source:sub(6)
 local armed=form:match('^thought%-') or form=='assassin'
 local body=armed and {INVEN=10,MAINHAND=1,BODY=1} or {INVEN=10}
 local weapon='longsword'
 if form=='thought-warrior' then weapon='battleaxe'
 elseif form=='thought-archer' then weapon='longbow';body.QUIVER=1
 elseif form=='thought-defender' then body.OFFHAND=1 end
 local equipment=armed and {{type='weapon',subtype=weapon,autoreq=true},{type='armor',subtype='heavy',autoreq=true}} or {}
 if body.OFFHAND then equipment[#equipment+1]={type='armor',subtype='shield',autoreq=true} end
 if body.QUIVER then equipment[#equipment+1]={type='ammo',subtype='arrow',autoreq=true} end
 local talents={}
 for id,rank in pairs(assert(form_talents[form])) do
  if NPC.talents_def[id] and policy.allowed_talent(id) then talents[id]=rank end
 end
 return NPC.new{
  name=row.name,type=row.kind,subtype=row.subtype,level_range={row.min},rank=row.rank,
  faction='enemies',display='g',color=colors.GREY,ai='tactical',
  ai_state={ai_move='move_complex',talent_in=2},body=body,max_life=100,life_rating=12,
  never_move=form=='rimebark' and 1 or nil,
  stats={str=16,dex=14,con=14},autolevel='warrior',combat={dam=8,atk=10},
  resolvers.talents(talents),resolvers.equip(equipment),
 }
end

local condition_talents={gloomy='T_GLOOM',deformed='T_DARK_TENDRILS',sick='T_AGONY'}

local function compatibility(row, raw)
 local actor=raw:clone()
 actor.name=row.name
 -- These standalone encounters have no native story, quest or boss-map exit.
 actor.on_die=nil
 actor.invulnerable=nil
 -- The placement operation owns exactly one requested actor.
 actor.make_escort=nil
 if actor.type=='construct' and actor.subtype=='weapon' then actor.on_added_to_level=nil end
 actor.ai=actor.ai or 'tactical'
 if actor.auto_classes then
  local allowed={}
  for _,class in ipairs(actor.auto_classes) do
   if policy.allowed_class(class.class) then allowed[#allowed+1]=class end
  end
  actor.auto_classes=allowed
 end
 for i=#actor,1,-1 do
  local resolver=actor[i]
  if type(resolver)=='table' then
   if resolver.__resolver=='racial_visual' then
    -- The headless Birther has no cosmetic dialog. The atlas owns the icon.
    table.remove(actor,i)
   elseif resolver.__resolver=='talents' and type(resolver[1])=='table' then
    local copy=table.clone(resolver)
    copy[1]={}
    for id,rank in pairs(resolver[1]) do
     if policy.allowed_talent(id) then copy[1][id]=rank end
    end
    actor[i]=copy
   end
  end
 end
 if row.variant then
  local id=condition_talents[row.variant]
  actor[#actor+1]=resolvers.talents{[id]={base=1,every=5,max=6}}
 end
 return actor
end

function M.sources()
 local sources,labels=json.array(),json.object()
 for _,group in ipairs(groups) do sources[#sources+1]=group.id;labels[group.id]=group.label end
 return sources,labels
end

function M.has_source(source)
 if source=='bestiary' then return true end
 for _,group in ipairs(groups) do if group.id==source then return true end end
 return false
end

function M.catalog(source)
 source=source or 'bestiary'
 local rows=json.array()
 for id,row in pairs(index) do
  if not row.unique and (source=='bestiary' or row.group==source) then
   rows[#rows+1]=json.object({enemy_id=source..':'..id,name=row.name,rank=row.rank})
  end
 end
 table.sort(rows,function(a,b)return a.enemy_id<b.enemy_id end)
 return rows
end

function M.template(id,source)
 local row=M.entry(id,source)
 if not row then return nil end
 if row.source:match('^form/') then return standalone_form(row) end
 local list=prototypes[row.source]
 if not list then list=load_source(row.source);prototypes[row.source]=list end
 local name=row.originalName or row.name
 local raw=row.key and list[row.key] or nil
 if not raw or raw.name~=name or raw.type~=row.kind or raw.subtype~=row.subtype then
  raw=nil
  for _,entity in ipairs(list) do
   if entity.name==name and entity.type==row.kind and entity.subtype==row.subtype then raw=entity;break end
  end
 end
 assert(raw,'missing native bestiary prototype: '..id)
 local actor=compatibility(row,raw)
 -- Expose the bounded selector on the actor so its icon survives renaming.
 actor._dm_bestiary_id='bestiary:'..id
 return actor,list
end

function M.entry(id,source)
 local row=index[id]
 if row and (not source or source=='bestiary' or row.group==source) then return row end
end

return M
