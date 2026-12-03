<?php declare(strict_types = 0);

/**
 * @var CView $this
 * @var array $data
 */

if ($data['error'] !== null) {
	$body = (new CTableInfo())->setNoDataMessage($data['error']);
}
else {
	$tile = $data['tile'];
	$body = (new CDiv([
		(new CDiv($tile['title']))->addClass('status-tile-title'),
		(new CDiv([
			(new CSpan($tile['value']))->addClass('status-tile-text'),
			$tile['units'] !== '' ? (new CSpan(' '.$tile['units']))->addClass('status-tile-units') : null
		]))->addClass('status-tile-value'),
		(new CDiv($tile['subtitle']))->addClass('status-tile-subtitle')
	]))
		->addClass('status-tile')
		->addClass($tile['stale'] ? 'is-stale' : null);

	if ($tile['color'] !== '') {
		$rgb = sscanf($tile['color'], '%02x%02x%02x');
		$luma = (0.2126 * $rgb[0] + 0.7152 * $rgb[1] + 0.0722 * $rgb[2]) / 255;
		$body
			->addClass('has-color')
			->addStyle('background-color: #'.$tile['color'].'; color: '.($luma > 0.6 ? '#1f2328' : '#ffffff').';');
	}
}

(new CWidgetView($data))
	->addItem($body)
	->show();
