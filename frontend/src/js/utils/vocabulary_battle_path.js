export const arenaDirections = {
  up: [0, -1], down: [0, 1], left: [-1, 0], right: [1, 0],
  'up-left': [-1, -1], 'up-right': [1, -1], 'down-left': [-1, 1], 'down-right': [1, 1],
}

export function arenaBearing(dx, dy) {
  const vertical = dy < 0 ? 'up' : dy > 0 ? 'down' : ''
  const horizontal = dx < 0 ? 'left' : dx > 0 ? 'right' : ''
  return vertical && horizontal ? `${vertical}-${horizontal}` : vertical || horizontal
}

export function arenaDistance(a, b) {
  return Math.max(Math.abs(a.x - b.x), Math.abs(a.y - b.y))
}

const matchingTile = (a, b) => a?.x === b?.x && a?.y === b?.y
const directions = Object.entries(arenaDirections)

// Server movement permits eight directions, with the opponent's tile blocked.
// A tap on the opponent stops one tile away instead of trying to enter that tile.
export function arenaPath(start, goal, blocker, width, height) {
  if (!start || !goal) return []
  const occupiedGoal = matchingTile(goal, blocker)
  const reached = tile => occupiedGoal ? arenaDistance(tile, goal) === 1 : matchingTile(tile, goal)
  const tileId = (x, y) => y * width + x
  const queue = [{x: start.x, y: start.y, from: null}]
  const visited = new Set([tileId(start.x, start.y)])
  for (let index = 0; index < queue.length; index++) {
    const here = queue[index]
    if (reached(here)) {
      const path = []
      for (let step = here; step.from; step = step.from) path.push({x: step.x, y: step.y, direction: step.direction})
      return path.reverse()
    }
    const stepOptions = directions.map(([direction, [dx, dy]]) => ({
      x: here.x + dx, y: here.y + dy, direction, from: here,
    }))
    stepOptions.sort((a, b) =>
      (Math.abs(a.x - goal.x) + Math.abs(a.y - goal.y)) - (Math.abs(b.x - goal.x) + Math.abs(b.y - goal.y)))
    for (const step of stepOptions) {
      const {x, y} = step
      if (x < 0 || y < 0 || x >= width || y >= height || matchingTile(step, blocker)) continue
      const id = tileId(x, y)
      if (visited.has(id)) continue
      visited.add(id)
      queue.push(step)
    }
  }
  return []
}
