/*
 * Combates del juego de Pokémon con el simulador de Pokémon Showdown (licencia MIT).
 * Lo arranca pokemon_showdown.py: lee una petición JSON por línea y contesta con otra línea.
 *
 * No guarda nada: cada petición trae la semilla, los equipos y todas las decisiones tomadas, y el combate se vuelve
 * a jugar desde el principio (un turno tarda en torno a un milisegundo). Así un combate sigue aunque el bot se reinicie.
 */
'use strict';

const readline = require('readline');
const {Battle, Dex} = require('pokemon-showdown');

const IDLE_MS = 15 * 60 * 1000; // Sin peticiones, se cierra para liberar memoria; el bot lo arranca otra vez
const IMMUNE_ABILITIES = {
	Ground: ['levitate', 'eartheater'], Electric: ['voltabsorb', 'lightningrod', 'motordrive'],
	Water: ['waterabsorb', 'stormdrain', 'dryskin'], Fire: ['flashfire', 'wellbakedbody'], Grass: ['sapsipper'],
};

/** Apunta la decisión de un bando. «pass» es gastar el turno en lanzar una ball: Showdown no lo permite y se hace aquí. */
function choose(battle, sideid, choice) {
	if (choice !== 'pass') return battle.choose(sideid, choice);
	const side = battle[sideid];
	if (side.requestState !== 'move') return false;
	side.clearChoice();
	side.choice.actions.push({choice: 'pass'});
	if (battle.allChoicesDone()) battle.commitChoices();
	return true;
}

/** Prepara el combate y repite las decisiones ya tomadas. */
function replay(request, choices) {
	const battle = new Battle({
		formatid: 'gen9customgame', seed: request.seed,
		p1: {name: request.p1.name, team: request.p1.team}, p2: {name: request.p2.name, team: request.p2.team},
	});
	for (const choice of choices) {
		if (!choose(battle, choice.slice(0, 2), choice.slice(3))) throw new Error(`Decisión no válida: ${choice}`);
	}
	return battle;
}

/** ¿Tiene que decidir algo ese bando? */
function mustChoose(battle, side) {
	const request = battle[side].activeRequest;
	return !battle.ended && !!request && !request.wait && !battle[side].isChoiceDone();
}

/** Parte de la vida que quitaría un movimiento, más o menos (para la IA). */
function estimate(battle, attacker, defender, moveid) {
	const move = battle.dex.moves.get(moveid);
	if (move.category === 'Status') return 0;
	const types = defender.getTypes();
	if (!battle.dex.getImmunity(move.type, types)) return 0;
	if ((IMMUNE_ABILITIES[move.type] || []).includes(defender.ability)) return 0;
	let power = move.basePower || 60; // Los que calculan su potencia, como uno normal
	if (Array.isArray(move.multihit)) power *= 3;
	else if (move.multihit) power *= move.multihit;
	if (move.flags.recharge || move.flags.charge) power /= 2;
	const physical = move.category === 'Physical';
	// Sin modificadores de habilidades u objetos: algunos solo se pueden calcular en mitad de un ataque
	const attack = attacker.getStat(physical ? 'atk' : 'spa', false, true);
	const defense = defender.getStat(physical ? 'def' : 'spd', false, true);
	let damage = (2 * attacker.level / 5 + 2) * power * attack / defense / 50 + 2;
	if (attacker.hasType(move.type)) damage *= 1.5;
	damage *= 2 ** battle.dex.getEffectiveness(move.type, types);
	return damage * (move.accuracy === true ? 1 : move.accuracy / 100) / defender.maxhp;
}

const bestHit = (battle, attacker, defender) =>
	Math.max(0, ...attacker.moveSlots.map(slot => estimate(battle, attacker, defender, slot.id)));
const pick = list => list[Math.floor(Math.random() * list.length)];

/** Posición (desde 1) del mejor sustituto contra el rival, o 0 si no hay ninguno. */
function bestSwitch(battle, side) {
	const foe = battle[side].foe.active[0];
	let best = 0, bestScore = -Infinity;
	battle[side].pokemon.forEach((mon, index) => {
		if (mon.isActive || mon.fainted) return;
		const score = bestHit(battle, mon, foe) - bestHit(battle, foe, mon);
		if (score > bestScore) [best, bestScore] = [index + 1, score];
	});
	return best;
}

/** Qué hace el rival. Los salvajes improvisan; los entrenadores buscan su mejor jugada. */
function think(battle, side, clever) {
	const request = battle[side].activeRequest;
	if (request.teamPreview) return 'default';
	if (request.forceSwitch) {
		const target = bestSwitch(battle, side);
		return target && clever ? `switch ${target}` : 'default';
	}
	const active = battle[side].active[0], foe = battle[side].foe.active[0];
	const options = request.active[0].moves.map((move, index) => ({...move, slot: index + 1})).filter(m => !m.disabled);
	if (!options.length) return 'default';
	if (options.length === 1) return `move ${options[0].slot}`;
	if (Math.random() < (clever ? 0.05 : 0.5)) return `move ${pick(options).slot}`;
	for (const option of options) option.value = option.id ? estimate(battle, active, foe, option.id) : 0;
	const best = options.reduce((a, b) => b.value > a.value ? b : a);
	const wounded = foe.hp / foe.maxhp;
	if (clever && best.value < wounded) {
		const status = options.filter(m => battle.dex.moves.get(m.id).category === 'Status');
		if (status.length && active.hp > active.maxhp / 2 && Math.random() < 0.25) return `move ${pick(status).slot}`;
		if (best.value < 0.12 && !request.active[0].trapped && !request.active[0].maybeTrapped) {
			const target = bestSwitch(battle, side);
			if (target && Math.random() < 0.6 && bestHit(battle, battle[side].pokemon[target - 1], foe) > best.value * 2) {
				return `switch ${target}`;
			}
		}
	}
	return `move ${best.slot}`;
}

/** El registro visto por quien lo sabe todo (Showdown repite algunas líneas: la secreta y la pública). */
function fullLog(battle) {
	const lines = [];
	for (let i = 0; i < battle.log.length; i++) {
		if (battle.log[i].startsWith('|split|')) {
			lines.push(battle.log[i + 1]);
			i += 2;
		} else {
			lines.push(battle.log[i]);
		}
	}
	return lines;
}

function describe(side) {
	return side.pokemon.map(mon => ({
		name: mon.name, species: mon.species.id, base: mon.baseSpecies.id, level: mon.level, hp: mon.hp, maxhp: mon.maxhp,
		status: mon.fainted ? 'fnt' : mon.status, active: mon.isActive, types: mon.getTypes(), ability: mon.ability,
		item: mon.item, boosts: mon.boosts, slot: mon.set.slot,
	}));
}

/**
 * Juega hasta la próxima decisión del jugador (p1). `input` es lo que acaba de decidir (nada al empezar).
 * Con `ia` el bando p2 lo lleva el ordenador: 'salvaje' o 'entrenador'.
 */
function play(request) {
	const choices = request.choices.slice();
	let battle = replay(request, choices);
	const decide = (side, choice) => {
		if (!choose(battle, side, choice)) return false;
		choices.push(`${side} ${choice}`);
		return true;
	};
	let input = request.input;
	for (let steps = 0; !battle.ended && steps < 50; steps++) {
		const waiting = mustChoose(battle, 'p1');
		const preview = waiting && battle.p1.activeRequest.teamPreview;
		if (waiting && !preview && !input) break;
		if (mustChoose(battle, 'p2')) {
			// Piensa sobre una copia: calcular gasta números aleatorios y cambiaría el combate
			let choice = 'default';
			try {
				choice = think(replay(request, choices), 'p2', request.ia !== 'salvaje');
			} catch (error) {
				process.stderr.write(`IA: ${error.stack}\n`); // Que no sepa qué hacer no puede parar el combate
			}
			if (!decide('p2', choice) && !decide('p2', 'default')) throw new Error(`La IA no puede hacer: ${choice}`);
		}
		if (preview) {
			if (!decide('p1', 'default')) throw new Error('No se pudo sacar al equipo');
		} else if (waiting) {
			if (!decide('p1', input)) return {invalid: battle.p1.choice.error || 'No se puede'};
			input = null;
		}
	}
	const log = fullLog(battle);
	return {
		choices, log: log.slice(request.seen || 0), seen: log.length, turn: battle.turn,
		request: battle.ended ? null : battle.p1.activeRequest, sides: [describe(battle.p1), describe(battle.p2)],
		ended: battle.ended, winner: !battle.ended ? null : battle.winner === request.p1.name ? 0 :
			battle.winner === request.p2.name ? 1 : 2,
	};
}

let idle;
function rest() {
	clearTimeout(idle);
	idle = setTimeout(() => process.exit(0), IDLE_MS);
}

Dex.mod('gen9').species.get('pikachu'); // Carga ya los datos, para que el primer turno no espere
readline.createInterface({input: process.stdin}).on('line', line => {
	rest();
	let id = null, answer;
	try {
		const request = JSON.parse(line);
		id = request.id;
		answer = play(request);
	} catch (error) {
		answer = {error: String(error && error.stack || error)};
	}
	process.stdout.write(JSON.stringify({id, ...answer}) + '\n');
}).on('close', () => process.exit(0));
rest();
