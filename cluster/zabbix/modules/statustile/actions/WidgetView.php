<?php declare(strict_types = 0);

namespace Modules\StatusTile\Actions;

use API,
	CControllerDashboardWidgetView,
	CControllerResponseData,
	CValueMapHelper,
	Manager;

/**
 * Ostatnia wartość pozycji jako kafelek. Wartość zmapowana jest pokazywana bez liczby
 * w nawiasie (w przeciwieństwie do wbudowanego widżetu „Item value”). Dane starsze niż
 * cztery interwały pozycji (co najmniej 2 min) są oznaczane paskami i podpisem „dane sprzed …”.
 */
class WidgetView extends CControllerDashboardWidgetView {

	// dane starsze niż max(4 × interwał, 120 s) są oznaczane jako nieaktualne
	private const STALE_FACTOR = 4;
	private const STALE_MIN = 120;

	protected function doAction(): void {
		$data = [
			'name' => $this->getInput('name', $this->widget->getDefaultName()),
			'user' => ['debug_mode' => $this->getDebugMode()],
			'error' => null,
			'tile' => null
		];

		$items = $this->fields_values['itemid']
			? API::Item()->get([
				'output' => ['itemid', 'name_resolved', 'value_type', 'units', 'delay'],
				'selectValueMap' => ['mappings'],
				'selectPreprocessing' => ['type', 'params'],
				'itemids' => $this->fields_values['itemid'],
				'webitems' => true
			])
			: [];

		if (!$items) {
			$data['error'] = _('No permissions to referred object or it does not exist!');
		}
		else {
			$data['tile'] = $this->makeTile($items[0]);
		}

		$this->setResponse(new CControllerResponseData($data));
	}

	private function makeTile(array $item): array {
		$title = $this->fields_values['title'] !== '' ? $this->fields_values['title'] : $item['name_resolved'];
		$last = Manager::History()->getLastValues([$item], 1);
		$tile = [
			'title' => $title,
			'subtitle' => $this->fields_values['subtitle'],
			'value' => '—',
			'units' => '',
			'color' => $this->fields_values['bg_color'],
			'stale' => false
		];

		if (!array_key_exists($item['itemid'], $last)) {
			$tile['subtitle'] = $this->fields_values['empty_text'];

			return $tile;
		}

		$point = $last[$item['itemid']][0];
		$raw = (string) $point['value'];
		$numeric = in_array($item['value_type'], [ITEM_VALUE_TYPE_FLOAT, ITEM_VALUE_TYPE_UINT64]);
		$mapped = CValueMapHelper::getMappedValue($item['value_type'], $raw, $item['valuemap']);

		if ($mapped !== false) {
			$tile['value'] = $mapped;
		}
		elseif ($numeric) {
			$item['valuemap'] = [];
			$formatted = formatHistoryValueRaw($raw, $item, false, [
				'decimals' => $this->fields_values['decimal_places'],
				'decimals_exact' => true,
				'small_scientific' => false,
				'zero_as_zero' => false
			]);
			$tile['value'] = $formatted['value'];
			$tile['units'] = $formatted['units'];
		}
		else {
			$tile['value'] = mb_substr($raw, 0, 200);
		}

		$color = $numeric ? $this->thresholdColor((float) $raw) : $this->patternColor($raw);

		if ($color !== null) {
			$tile['color'] = $color;
		}

		$limit = $this->staleLimit($item);
		$age = time() - (int) $point['clock'];
		$tile['stale'] = $limit !== null && $age > $limit;

		if ($tile['stale']) {
			$tile['subtitle'] = 'dane sprzed '.convertUnitsS($age);
		}

		return $tile;
	}

	/**
	 * Wiek danych, po którym kafelek jest nieaktualny, albo null, gdy nie da się tego ocenić:
	 * pozycje bez interwału (trapper, zależne) i z krokiem „odrzuć niezmienione” bez pulsu
	 * zapisują tylko zdarzenia. Przy kroku „odrzuć niezmienione z pulsem” limit to dwa pulsy.
	 */
	private function staleLimit(array $item): ?int {
		$delay = (int) timeUnitToSeconds($item['delay'], true);

		if ($delay <= 0) {
			return null;
		}

		$limit = max(self::STALE_MIN, self::STALE_FACTOR * $delay);

		foreach ($item['preprocessing'] as $step) {
			if ($step['type'] == ZBX_PREPROC_THROTTLE_VALUE) {
				return null;
			}

			if ($step['type'] == ZBX_PREPROC_THROTTLE_TIMED_VALUE) {
				$limit = max($limit, 2 * (int) timeUnitToSeconds($step['params'], true));
			}
		}

		return $limit;
	}

	private function thresholdColor(float $value): ?string {
		$color = null;
		$thresholds = $this->fields_values['thresholds'];
		usort($thresholds, static fn($a, $b) => (float) $a['threshold'] <=> (float) $b['threshold']);

		foreach ($thresholds as $threshold) {
			if ((float) $threshold['threshold'] > $value) {
				break;
			}

			$color = $threshold['color'];
		}

		return $color;
	}

	private function patternColor(string $value): ?string {
		foreach (preg_split('/\R/', $this->fields_values['highlights']) as $line) {
			$line = trim($line);

			if (!preg_match('/^(.*\S)\s+#?([0-9A-Fa-f]{6})$/', $line, $match)) {
				continue;
			}

			$regex = '/'.str_replace('/', '\/', $match[1]).'/u';

			if (@preg_match($regex, $value) === 1) {
				return strtoupper($match[2]);
			}
		}

		return null;
	}
}
