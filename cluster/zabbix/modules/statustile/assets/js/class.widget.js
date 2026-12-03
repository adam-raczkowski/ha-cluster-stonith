/*
 * Kafelek stanu: po każdym odświeżeniu i zmianie rozmiaru dopasowuje czcionkę wartości
 * tak, by mieściła się w kafelku (bez obcinania „…”).
 */
class CWidgetStatusTile extends CWidget {

	setContents(response) {
		super.setContents(response);
		this._fitText();
	}

	onResize() {
		super.onResize();
		this._fitText();
	}

	hasPadding() {
		return false;
	}

	_fitText() {
		const tile = this._body.querySelector('.status-tile');

		if (tile === null) {
			return;
		}

		const value = tile.querySelector('.status-tile-value');
		const title = tile.querySelector('.status-tile-title');
		const subtitle = tile.querySelector('.status-tile-subtitle');
		const height = tile.clientHeight;
		const width = tile.clientWidth - 16;

		// tytuł i wartość zmniejszane, aż zmieszczą się w szerokości; wartość ma górny limit,
		// żeby krótkie słowa („Jest”) nie były wielokrotnie większe od dłuższych w sąsiednich kafelkach
		this._fit(title, Math.max(11, Math.min(16, Math.round(height * 0.14))), 10, width);
		this._fit(value, Math.max(14, Math.min(60, Math.round(height * 0.34), Math.round(width * 0.24))), 12, width);
		subtitle.style.fontSize = `${Math.max(10, Math.min(13, Math.round(height * 0.1)))}px`;
	}

	_fit(element, start, minimum, width) {
		let size = start;
		element.style.fontSize = `${size}px`;

		while (size > minimum && element.scrollWidth > width) {
			size -= 1;
			element.style.fontSize = `${size}px`;
		}
	}
}
