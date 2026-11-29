local M = {}
local json = require 'json_validate'

local function initial_target(view, typ, actor, map)
 local function seen(other)
  return type(other)=='table' and other.x and other.y and map.seens(other.x,other.y) and actor:canSee(other)
 end
 view.target={x=actor.x,y=actor.y}
 local previous = game.target.target.entity
 local target = seen(typ.default_target) and typ.default_target or nil
 if not target and seen(previous) and previous~=actor and
  (typ.first_target=='friend' or actor:reactionToward(previous)<0 or typ.no_start_scan) then
  target=previous
 end
 if target then
  view.target={x=target.x,y=target.y,entity=target}
 elseif not typ.no_start_scan then
  local filter=typ.custom_scan_filter
  if not filter and not typ.no_first_target_filter then
   filter=function(other)
    local friendly=actor:reactionToward(other)>=0
    return friendly==(typ.first_target=='friend')
   end
  end
  view:scan(5,nil,actor.x,actor.y,filter,view.target_type.scan_on)
 end
end

function M.read(state, params)
 local map, actor = state.map, state.player
 local x, y = params.x, params.y
 if not map or type(x) ~= 'number' or type(y) ~= 'number' or x % 1 ~= 0 or y % 1 ~= 0 or not map:isBound(x, y) then
  return nil, 'invalid_target'
 end
 local direction = params.direction
 if direction ~= nil and (type(direction) ~= 'number' or direction % 1 ~= 0 or direction < 1 or direction > 9) then
  return nil, 'invalid_target_direction'
 end
 local inputs = require 'native_inputs'
 local typ, talent
 if params.input_id ~= nil then
  typ = inputs.target_type(params.input_id)
  if not typ then return nil, 'stale_input' end
 elseif not inputs.has_pending() and type(params.talent) == 'string' and actor:knowTalent(params.talent) then
  local actions = require 'native_actions'
  local kind = actions.target_kind(params.talent)
  if kind == 'hostile' or kind == 'grid' or params.talent == actor.T_SHOOT then
   talent = actor:getTalentFromId(params.talent)
  end
 end
 if not typ and not talent then return nil, 'preview_unavailable' end

 -- The desktop renderer already computes terrain, actor and corner blocking,
 -- custom target shapes and area tiles. Collect its highlights without a display.
 local Target = require 'engine.Target'
 local caches = {}
 local function isolate_sight(a)
  if type(a)~='table' or caches[a] then return end
  local original = rawget(a,'can_see_cache')
  caches[a]={original=original}
  if original then
   local copy = setmetatable({},getmetatable(original))
   for other,values in pairs(original) do copy[other]=table.clone(values,false) end
   rawset(a,'can_see_cache',copy)
  end
 end
 local function copy_type(t)
  isolate_sight(t.source_actor)
  local copy = table.clone(t)
  if copy.multiple then
   for index, part in ipairs(copy) do copy[index] = copy_type(part) end
  end
  return copy
 end
 local cells, by_tile = json.array(), {}
 local view = setmetatable({
  active=true, source_actor=actor, target={x=x, y=y},
  sb='path', sr='blocked', sy='uncertain', sg='area', syg='uncertain_area',
 }, {__index=Target})
 local saved_rng, saved_stopped = rng.state_get(), rawget(_G, 'stopped')
 local ok, err = pcall(function()
  isolate_sight(actor)
  if talent then
   typ = type(talent.target)=='function' and talent.target(actor, talent) or talent.target
  end
  if type(typ)~='table' then return end
  local definition = copy_type(typ)
  if talent then definition.talent_mode=actor:getCurrentTalentMode() end
  view.target_type = view:getType(definition)
  if params.initial==true then
   initial_target(view,typ,actor,map)
   x,y=view.target.x,view.target.y
  elseif direction then
   view:scan(direction,nil,x,y,nil,view.target_type.scan_on)
   x,y=view.target.x,view.target.y
  end
  view:realDisplay(0, 0, function(color, px, py)
   if not map:isBound(px, py) then return end
   local key = px + py * map.w
   local cell = by_tile[key]
   if not cell then
    cell = json.object({x=px, y=py})
    by_tile[key] = cell
    cells[#cells+1] = cell
   end
   if color == view.sg or color == view.syg then cell.area = color
   elseif color == view.sb or color == view.sr or color == view.sy then cell.path = color end
  end)
 end)
 rng.state_set(saved_rng)
 for a,cache in pairs(caches) do rawset(a,'can_see_cache',cache.original) end
 rawset(_G, 'stopped', saved_stopped)
 if not ok then
  print('Target preview unavailable: '..tostring(err))
  return nil, 'preview_unavailable'
 end
 if not view.target_type then return nil, 'preview_unavailable' end
 return {x=x, y=y, cells=cells}
end

return M
