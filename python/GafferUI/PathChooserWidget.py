##########################################################################
#
#  Copyright (c) 2011, John Haddon. All rights reserved.
#  Copyright (c) 2011-2013, Image Engine Design Inc. All rights reserved.
#
#  Redistribution and use in source and binary forms, with or without
#  modification, are permitted provided that the following conditions are
#  met:
#
#      * Redistributions of source code must retain the above
#        copyright notice, this list of conditions and the following
#        disclaimer.
#
#      * Redistributions in binary form must reproduce the above
#        copyright notice, this list of conditions and the following
#        disclaimer in the documentation and/or other materials provided with
#        the distribution.
#
#      * Neither the name of John Haddon nor the names of
#        any other contributors to this software may be used to endorse or
#        promote products derived from this software without specific prior
#        written permission.
#
#  THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS
#  IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO,
#  THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
#  PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR
#  CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL,
#  EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO,
#  PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR
#  PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF
#  LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING
#  NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
#  SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
#
##########################################################################

import functools
import os
import pathlib
import re
import weakref

import imath

import IECore

import Gaffer
import GafferUI

from Qt import QtCore
from Qt import QtWidgets

class PathChooserWidget( GafferUI.Widget ) :

	def __init__( self, path, previewTypes=[], allowMultipleSelection=False, bookmarks=None, **kw ) :

		self.__column = GafferUI.ListContainer( GafferUI.ListContainer.Orientation.Vertical, spacing=8 )

		GafferUI.Widget.__init__( self, self.__column, **kw )

		# we use this temporary path for our child widgets while constructing, and then call
		# self.setPath() to replace it with the real thing. this lets us avoid duplicating the
		# logic we need in setPath().
		tmpPath = Gaffer.DictPath( {}, "/" )
		with self.__column :

			with GafferUI.ListContainer( GafferUI.ListContainer.Orientation.Vertical, spacing = 4 ) as browserFrame :

				# Override this so we can customise the appearance of only this list container
				browserFrame._qtWidget().setObjectName( "gafferPathListingContainer" )

				# row for manipulating current directory
				with GafferUI.ListContainer( GafferUI.ListContainer.Orientation.Horizontal, spacing = 4, borderWidth = 8 ) :

					self.__backButton = GafferUI.Button( image = "historyBack.png", hasFrame = False, toolTip = "Back" )
					self.__backButton.clickedSignal().connect( Gaffer.WeakMethod( self.__backButtonClicked ) )

					self.__forwardButton = GafferUI.Button( image = "historyForward.png", hasFrame = False, toolTip = "Forward" )
					self.__forwardButton.clickedSignal().connect( Gaffer.WeakMethod( self.__forwardButtonClicked ) )

					upButton = GafferUI.Button( image = "pathUpArrow.png", hasFrame=False )
					upButton.setToolTip( "Up one level" )
					upButton.clickedSignal().connect( Gaffer.WeakMethod( self.__upButtonClicked ) )

					reloadButton = GafferUI.Button( image = "refresh.png", hasFrame=False )
					reloadButton.setToolTip( "Refresh view" )
					reloadButton.clickedSignal().connect( Gaffer.WeakMethod( self.__reloadButtonClicked ) )

					self.__displayModeButton = GafferUI.Button( image = "pathListingTree.png", hasFrame=False )
					self.__displayModeButton.setToolTip( "Toggle between list and tree views" )
					self.__displayModeButton.clickedSignal().connect( Gaffer.WeakMethod( self.__displayModeButtonClicked ) )

					self.__bookmarksButton = GafferUI.MenuButton(
						image = "bookmarks.png",
						hasFrame=False,
						menu = GafferUI.Menu( Gaffer.WeakMethod( self.__bookmarksMenuDefinition ) ),
					)
					self.__bookmarksButton.setToolTip( "Bookmarks" )
					self.__bookmarksButton.dragEnterSignal().connect( Gaffer.WeakMethod( self.__bookmarksButtonDragEnter ) )
					self.__bookmarksButton.dragLeaveSignal().connect( Gaffer.WeakMethod( self.__bookmarksButtonDragLeave ) )
					self.__bookmarksButton.dropSignal().connect( Gaffer.WeakMethod( self.__bookmarksButtonDrop ) )

					GafferUI.Spacer( imath.V2i( 2, 2 ) )

					# The current directory is shown as clickable bread crumbs, and can be
					# switched to a text field for typing or pasting a whole path.
					self.__breadCrumbsWidget = GafferUI.BreadCrumbsWidget( tmpPath, parenting = { "expand" : True } )
					self.__dirPathWidget = GafferUI.PathWidget( tmpPath, parenting = { "expand" : True } )
					self.__dirPathWidget.setVisible( False )
					self.__dirPathWidget.activatedSignal().connect( Gaffer.WeakMethod( self.__dirPathWidgetActivated ) )

					self.__editPathButton = GafferUI.Button( image = "editOff.png", hasFrame = False, toolTip = "Type or paste a path" )
					self.__editPathButton.clickedSignal().connect( Gaffer.WeakMethod( self.__editPathButtonClicked ) )

				# A row of switches, shown for file system paths only : those for the
				# filters of the path, then those for grouping UDIM tiles and frame
				# sequences.
				with GafferUI.ListContainer( GafferUI.ListContainer.Orientation.Horizontal, spacing = 16, borderWidth = 4 ) as self.__groupingRow :

					GafferUI.Spacer( imath.V2i( 4, 1 ) )

					self.__filterSwitchRow = GafferUI.ListContainer( GafferUI.ListContainer.Orientation.Horizontal, spacing = 16 )

					with GafferUI.ListContainer( GafferUI.ListContainer.Orientation.Horizontal, spacing = 16 ) :

						self.__udimSwitch = GafferUI.BoolWidget(
							"Group UDIMs", displayMode = GafferUI.BoolWidget.DisplayMode.Switch,
							toolTip = "Shows the tiles of each UDIM texture, named <code>name.1001.ext</code> or "
								"<code>name_1001.ext</code> with tile numbers from 1001 to 1999, as a single "
								"<code>name.&lt;UDIM&gt;.ext</code> file. Frame sequences numbered in that range are "
								"grouped too, so turn this off to choose single frames."
						)
						self.__udimSwitch.stateChangedSignal().connect( Gaffer.WeakMethod( self.__udimSwitchChanged ) )

						self.__sequenceSwitch = GafferUI.BoolWidget(
							"Group sequences", displayMode = GafferUI.BoolWidget.DisplayMode.Switch,
							toolTip = "Shows numbered frames, such as <code>name.0001.ext</code>, <code>name.0002.ext</code> "
								"and so on, as a single <code>name.####.ext</code> sequence. Turn this off to choose single frames."
						)
						self.__sequenceSwitch.stateChangedSignal().connect( Gaffer.WeakMethod( self.__sequenceSwitchChanged ) )

					GafferUI.Spacer( imath.V2i( 1 ), parenting = { "expand" : True } )

				self.__udimFilter = _UDIMPathFilter()
				self.__udimFilter.setEnabled( PathChooserWidget.__groupUDIMs )
				self.__udimSwitch.setState( PathChooserWidget.__groupUDIMs )
				self.__sequenceFilter = _SequencePathFilter()
				self.__sequenceFilter.setEnabled( PathChooserWidget.__groupSequences )
				self.__sequenceSwitch.setState( PathChooserWidget.__groupSequences )

				# Places on the left, then the directory listing and preview. The listing
				# and preview keep a SplitContainer of their own, because clients such as
				# the BrowserEditor expect the listing's SplitContainer to hold just those two.
				with GafferUI.SplitContainer(
					GafferUI.SplitContainer.Orientation.Horizontal,
					parenting = { "expand" : True }
				) as placesSplitContainer :

					self.__placesWidget = _PlacesWidget( Gaffer.WeakMethod( self.__placeChosen ) )

					with GafferUI.SplitContainer( GafferUI.SplitContainer.Orientation.Horizontal ) as splitContainer :

						self.__directoryListing = GafferUI.PathListingWidget(
							tmpPath,
							selectionMode = GafferUI.PathListingWidget.SelectionMode.Rows if allowMultipleSelection else GafferUI.PathListingWidget.SelectionMode.Row
						)
						self.__directoryListing.displayModeChangedSignal().connect( Gaffer.WeakMethod( self.__displayModeChanged ) )
						if len( previewTypes ) :
							self.__previewWidget = GafferUI.CompoundPathPreview( tmpPath, childTypes=previewTypes )
						else :
							self.__previewWidget = None

					if len( splitContainer ) > 1 :
						splitContainer.setSizes( [ 2, 1 ] ) # give priority to the listing over the preview

				placesSplitContainer.setSizes( [ 1, 5 ] )

				# filter section
				self.__filterFrame = GafferUI.Frame( borderWidth=4, borderStyle=GafferUI.Frame.BorderStyle.None_ )
				self.__filter = None

			# path
			self.__pathWidget = GafferUI.PathWidget( tmpPath )
			self.__pathWidget.setVisible( allowMultipleSelection == False )

		self.__pathSelectedSignal = GafferUI.WidgetSignal()

		self.__directoryListing.selectionChangedSignal().connect( Gaffer.WeakMethod( self.__listingSelectionChanged ) )
		self.__directoryListing.pathSelectedSignal().connect( Gaffer.WeakMethod( self.__pathSelected ) )
		self.__pathWidget.activatedSignal().connect( Gaffer.WeakMethod( self.__pathSelected ) )

		self.__backHistory = []
		self.__forwardHistory = []
		self.__currentDirectory = None
		self.__navigatingHistory = False

		self.__path = None
		self.__bookmarks = None
		self.setPath( path )
		self.setBookmarks( bookmarks )

	def getPath( self ) :

		return self.__path

	def setPath( self, path ) :

		if path.isSame( self.__path ) :
			return

		self.__path = path

		# the path bar at the top of the window uses a modified path to make sure it can
		# only display directories and never be used to choose leaf files. we apply the necessary filter
		# to achieve that in __updateFilter. we don't worry about getting the contents of this path correct
		# immediately - we'll do that in __pathChanged() at the end of this method.
		self.__dirPath = self.__path.copy()
		self.__dirPathWidget.setPath( self.__dirPath )
		self.__breadCrumbsWidget.setPath( self.__dirPath )

		# the listing also uses a modified path of it's own.
		self.__listingPath = self.__path.copy()
		self.__updateListingFilter()
		self.__directoryListing.setPath( self.__listingPath )

		# the main path widget is actually allowed to edit the real path
		self.__pathWidget.setPath( self.__path )

		# and the preview widget must also use the real path
		if self.__previewWidget is not None :
			self.__previewWidget.setPath( self.__path )

		# set up the signals we need to keep everything glued together
		self.__pathChangedConnection = self.__path.pathChangedSignal().connect(
			Gaffer.WeakMethod( self.__pathChanged ), scoped = True
		)
		self.__dirPathChangedConnection = self.__dirPath.pathChangedSignal().connect(
			Gaffer.WeakMethod( self.__dirPathChanged ), scoped = True
		)
		self.__listingPathChangedConnection = self.__listingPath.pathChangedSignal().connect(
			Gaffer.WeakMethod( self.__listingPathChanged ), scoped = True
		)

		self.__updateFilter()
		self.__pathChanged( self.__path )
		self.__updatePlaces()

	def getBookmarks( self ) :

		return self.__bookmarks

	def setBookmarks( self, bookmarks ) :

		self.__bookmarks = bookmarks
		self.__bookmarksButton.setVisible( self.__bookmarks is not None )
		self.__updatePlaces()

	## Returns the PathWidget used for text-based path entry. Note that this Widget is hidden when multiple
	# selection is enabled.
	def pathWidget( self ) :

		return self.__pathWidget

	## Returns the PathListingWidget used for displaying the paths to choose from.
	def pathListingWidget( self ) :

		return self.__directoryListing

	## Returns the PathWidget used for displaying and editing the current directory.
	def directoryPathWidget( self ) :

		return self.__dirPathWidget

	## This signal is emitted when the user has selected a path.
	def pathSelectedSignal( self ) :

		return self.__pathSelectedSignal

	def __listingSelectionChanged( self, widget ) :

		assert( widget is self.__directoryListing )

		selection = self.__directoryListing.getSelection()
		if selection.isEmpty() :
			return

		with Gaffer.Signals.BlockedConnection( self.__pathChangedConnection ) :
			self.__path.setFromString( selection.paths()[0] )

	# This slot is connected to the pathSelectedSignals of the children and just forwards
	# them to our own pathSelectedSignal.
	def __pathSelected( self, childWidget ) :

		self.pathSelectedSignal()( self )

	def __upButtonClicked( self, button ) :

		if not len( self.__dirPath ) :
			return

		del self.__dirPath[-1]

	def __reloadButtonClicked( self, button ) :

		self.__listingPath.pathChangedSignal()( self.__listingPath )

	def __updateFilter( self ) :

		newFilter = self.__path.getFilter()
		if self.__filter is not None and self.__filter.isSame( newFilter ) :
			return

		# For file system paths, "Group sequences" takes the place of the standard
		# "Show sequences" filter. That filter's Concise mode would also turn single
		# numbered files, such as `rock_A1_normal.png`, into one frame sequences
		# (`rock_A#_normal.png`), so we set it to list the frames instead, and leave
		# the grouping to our own filter, which needs at least two frames.
		if isinstance( self.__path, Gaffer.FileSystemPath ) :
			with Gaffer.Signals.BlockedConnection( ( self.__pathChangedConnection, self.__dirPathChangedConnection, self.__listingPathChangedConnection ) ) :
				for f in _fileSequenceFilters( newFilter ) :
					f.setEnabled( True )
					f.setMode( Gaffer.FileSequencePathFilter.Keep.Verbose )

		# update the directory path filter to include
		# the new filter, but with the additional removal
		# of leaf paths. block the signal because otherwise
		# we'd end up truncating the main path in __dirPathChanged.
		with Gaffer.Signals.BlockedConnection( self.__dirPathChangedConnection ) :
			if newFilter is not None :
				self.__dirPath.setFilter(
					Gaffer.CompoundPathFilter(
						[
							Gaffer.LeafPathFilter(),
							newFilter,
						]
					)
				)
			else :
				self.__dirPath.setFilter( Gaffer.LeafPathFilter() )

		# update ui for displaying the filter. For file system paths, the on/off
		# filters are shown as switches in the row at the top, and only the others,
		# such as the search field, are shown at the bottom.
		newFilterUI = None
		switchWidgets = []
		if isinstance( self.__path, Gaffer.FileSystemPath ) and isinstance( newFilter, Gaffer.CompoundPathFilter ) :
			otherWidgets = []
			for f in newFilter.getFilters() :
				if isinstance( f, Gaffer.FileSequencePathFilter ) :
					continue
				widget = GafferUI.PathFilterWidget.create( f )
				if widget is None :
					continue
				if _isSearchFilter( f ) :
					otherWidgets.append( widget )
				else :
					_showAsSwitches( widget )
					switchWidgets.append( widget )
			if len( otherWidgets ) == 1 :
				newFilterUI = otherWidgets[0]
			elif otherWidgets :
				newFilterUI = GafferUI.ListContainer( GafferUI.ListContainer.Orientation.Horizontal, spacing = 4 )
				newFilterUI[:] = otherWidgets
		elif newFilter is not None :
			newFilterUI = GafferUI.PathFilterWidget.create( newFilter )

		self.__filterSwitchRow[:] = switchWidgets

		self.__filterFrame.setChild( newFilterUI )
		self.__filterFrame.setVisible( newFilterUI is not None )

		self.__filter = newFilter
		self.__updateListingFilter()

	def __pathChanged( self, path ) :

		self.__updateFilter()

		# update the directory path and the listing path, but only if we're
		# in list mode rather than tree mode.
		if self.__directoryListing.getDisplayMode() == GafferUI.PathListingWidget.DisplayMode.List :
			pathCopy = path.copy()
			if pathCopy.isLeaf() :
				del pathCopy[-1]
			pathCopy.truncateUntilValid()
			with Gaffer.Signals.BlockedConnection( ( self.__dirPathChangedConnection, self.__listingPathChangedConnection ) ) :
				self.__dirPath.setFromPath( pathCopy )
				self.__listingPath.setFromPath( pathCopy )
		else :
			# if we're in tree mode then we instead scroll to display the new path
			self.__directoryListing.scrollToPath( path )

		# and update the selection in the listing
		if path.isLeaf() :
			self.__directoryListing.setSelection( IECore.PathMatcher( [ str( path ) ] ) )
		else :
			self.__directoryListing.setSelection( IECore.PathMatcher() )

		self.__recordDirectory()

	def __dirPathChanged( self, dirPath ) :

		# update the main path and the listing path
		dirPathCopy = dirPath.copy()
		dirPathCopy.truncateUntilValid()
		with Gaffer.Signals.BlockedConnection( ( self.__pathChangedConnection, self.__listingPathChangedConnection ) ) :
			self.__path.setFromPath( dirPathCopy )
			self.__listingPath.setFromPath( dirPathCopy )

		self.__recordDirectory()

	def __listingPathChanged( self, listingPath ) :

		assert( listingPath.isSame( self.__listingPath ) )

		# update the directory path and the main path
		with Gaffer.Signals.BlockedConnection( ( self.__pathChangedConnection, self.__dirPathChangedConnection ) ) :
			self.__dirPath[:] = listingPath[:]
			self.__path[:] = listingPath[:]

		self.__recordDirectory()

	# History
	# =======
	#
	# Every directory we visit is recorded, so that the back and forward
	# buttons can move through them as they do in a web browser.

	def __recordDirectory( self ) :

		directory = str( self.__dirPath )
		if directory == self.__currentDirectory :
			return

		if self.__currentDirectory is not None and not self.__navigatingHistory :
			self.__backHistory.append( self.__currentDirectory )
			del self.__backHistory[:-self.__maxHistory]
			self.__forwardHistory = []

		self.__currentDirectory = directory
		self.__backButton.setEnabled( bool( self.__backHistory ) )
		self.__forwardButton.setEnabled( bool( self.__forwardHistory ) )
		self.__placesWidget.setCurrentDirectory( directory )

	__maxHistory = 100

	def __navigateHistory( self, fromHistory, toHistory ) :

		if not fromHistory :
			return

		directory = fromHistory.pop()
		toHistory.append( self.__currentDirectory )

		self.__navigatingHistory = True
		try :
			self.__dirPath.setFromString( directory )
		finally :
			self.__navigatingHistory = False

		# The directory may have been deleted since we visited it, in which
		# case `__dirPathChanged()` will have truncated it to a valid one.
		self.__recordDirectory()

	def __backButtonClicked( self, button ) :

		self.__navigateHistory( self.__backHistory, self.__forwardHistory )

	def __forwardButtonClicked( self, button ) :

		self.__navigateHistory( self.__forwardHistory, self.__backHistory )

	# Directory editing
	# =================

	def __editPathButtonClicked( self, button ) :

		self.__setPathEditable( not self.__dirPathWidget.getVisible() )

	def __setPathEditable( self, editable ) :

		self.__dirPathWidget.setVisible( editable )
		self.__breadCrumbsWidget.setVisible( not editable )
		self.__editPathButton.setImage( "editOn.png" if editable else "editOff.png" )
		if editable :
			self.__dirPathWidget.grabFocus()
			self.__dirPathWidget.setSelection( 0, len( self.__dirPathWidget.getText() ) )

	def __dirPathWidgetActivated( self, widget ) :

		# Return has been pressed, and `PathWidget` has already updated the path
		# from the text. Go back to the bread crumbs.
		self.__setPathEditable( False )

	# UDIMs and sequences
	# ===================
	#
	# The listing path has its own filter : the filter of the main path, plus
	# our filters for grouping UDIM tiles and frame sequences.

	## Remembered between choosers, as they're preferences about how to work.
	__groupUDIMs = True
	__groupSequences = True

	def __updateListingFilter( self ) :

		if getattr( self, "_PathChooserWidget__listingPath", None ) is None :
			return

		isFileSystem = isinstance( self.__path, Gaffer.FileSystemPath )
		self.__groupingRow.setVisible( isFileSystem )
		self.__sequenceSwitch.setVisible( self.__sequencesAllowed() )

		pathFilter = self.__path.getFilter()
		if isFileSystem :
			# UDIMs come first, so their tiles aren't taken for frames.
			pathFilter = Gaffer.CompoundPathFilter(
				( [ pathFilter ] if pathFilter is not None else [] ) + [ self.__udimFilter, self.__sequenceFilter ]
			)

		with Gaffer.Signals.BlockedConnection( getattr( self, "_PathChooserWidget__listingPathChangedConnection", () ) ) :
			self.__updateSequenceFilter()
			self.__listingPath.setFilter( pathFilter )

	def __udimSwitchChanged( self, switch ) :

		PathChooserWidget.__groupUDIMs = switch.getState()
		self.__udimFilter.setEnabled( switch.getState() )

	def __sequenceSwitchChanged( self, switch ) :

		PathChooserWidget.__groupSequences = switch.getState()
		self.__updateSequenceFilter()

	## Sequences can only be chosen if the path includes them. Otherwise a sequence
	# would be an invalid path, so we don't group frames into sequences at all, and
	# hide the switch.
	def __sequencesAllowed( self ) :

		path = getattr( self, "_PathChooserWidget__path", None )
		return isinstance( path, Gaffer.FileSystemPath ) and path.getIncludeSequences()

	def __updateSequenceFilter( self ) :

		enabled = self.__sequenceSwitch.getState() and self.__sequencesAllowed()
		if self.__sequenceFilter.getEnabled() != enabled :
			self.__sequenceFilter.setEnabled( enabled )

	# Places
	# ======

	def __updatePlaces( self ) :

		if self.__path is None :
			return

		# Places only make sense for the file system, so we hide them for
		# any other type of path.
		visible = isinstance( self.__path, Gaffer.FileSystemPath )
		self.__placesWidget.setVisible( visible )
		if visible :
			self.__placesWidget.update( self.__bookmarks, self )
			self.__placesWidget.setCurrentDirectory( str( self.__dirPath ) )

	def __placeChosen( self, directory ) :

		self.__dirPath.setFromString( directory )

	def __displayModeButtonClicked( self, button ) :

		mode = self.__directoryListing.getDisplayMode()
		if mode == GafferUI.PathListingWidget.DisplayMode.List :
			mode = GafferUI.PathListingWidget.DisplayMode.Tree
		else :
			mode = GafferUI.PathListingWidget.DisplayMode.List

		self.__directoryListing.setDisplayMode( mode )

		# if we're going back to list mode, then we need to update the directory and listing paths,
		# because they're not changed as we navigate in tree mode.
		if mode == GafferUI.PathListingWidget.DisplayMode.List :
			self.__pathChanged( self.__path )

	def __displayModeChanged( self, pathListing ) :

		assert( pathListing is self.__directoryListing )

		if pathListing.getDisplayMode() == GafferUI.PathListingWidget.DisplayMode.List :
			buttonImage = "pathListingTree.png"
		else :
			buttonImage = "pathListingList.png"

		self.__displayModeButton.setImage( buttonImage )

	def __bookmarksMenuDefinition( self ) :

		m = IECore.MenuDefinition()

		unbookmarkableLocations = set()
		testPath = self.__dirPath.copy()
		for name in self.__bookmarks.names() :
			bookmark = self.__bookmarks.get( name, forWidget=self )
			testPath.setFromString( bookmark )
			m.append(
				"/" + name,
				{
					"command" : functools.partial( self.__path.setFromString, bookmark ),
					"active" : testPath.isValid(),
					"description" : bookmark,
				}
			)
			unbookmarkableLocations.add( bookmark )

		recents = self.__bookmarks.recents()
		if recents :
			m.append( "/RecentDivider", { "divider" : True } )
			for i, bookmark in enumerate( reversed( recents ) ) :
				testPath.setFromString( bookmark )
				m.append(
					"/Recent/%d" % i,
					{
						"command" : functools.partial( self.__path.setFromString, bookmark ),
						"active" : testPath.isValid(),
						"description" : bookmark,
						"label" : bookmark,
					}
				)

		m.append( "/SaveDeleteDivider", { "divider" : True } )

		for name in self.__bookmarks.names( persistent=True ) :
			m.append( "/Delete/" + name, { "command" : functools.partial( Gaffer.WeakMethod( self.__removeBookmark ), name ) } )

		m.append( "/Add Bookmark...", {
			"command" : Gaffer.WeakMethod( self.__saveBookmark ),
			"active" : self.__dirPath.isValid() and str( self.__dirPath ) not in unbookmarkableLocations,
		} )

		return m

	def __bookmarksButtonDropPath( self, event ) :

		string = None
		if isinstance( event.data, IECore.StringData ) :
			string = event.data.value
		elif isinstance( event.data, IECore.StringVectorData ) and len( event.data ) == 1 :
			string = event.data[0]

		if string is None :
			return None

		for name in self.__bookmarks.names() :
			if string == self.__bookmarks.get( name ) :
				return None

		testPath = self.__path.copy()
		testPath.setFromString( string )
		if not testPath.isValid() :
			return None

		return testPath

	def __bookmarksButtonDragEnter( self, button, event ) :

		if self.__bookmarksButtonDropPath( event ) is None :
			return False

		button.setHighlighted( True )
		return True

	def __bookmarksButtonDragLeave( self, button, event ) :

		button.setHighlighted( False )
		return True

	def __bookmarksButtonDrop( self, button, event ) :

		GafferUI.Pointer.setCurrent( None )
		self.__saveBookmark( self.__bookmarksButtonDropPath( event ) )
		button.setHighlighted( False )

	def __saveBookmark( self, path = None ) :

		if path is None :
			path = self.__dirPath

		name = path[-1] if len( path ) else "Root"
		d = GafferUI.TextInputDialogue( initialText=name, title="Save Bookmark", confirmLabel="Save" )
		name = d.waitForText( parentWindow = self.ancestor( GafferUI.Window ) )

		if name is not None :
			self.__bookmarks.add( name, str( path ), persistent=True )
			self.__updatePlaces()

	def __removeBookmark( self, name, *unused ) :

		self.__bookmarks.remove( name )
		self.__updatePlaces()

# Filter switches
# ===============

## Returns True for the search filter made by `FileSystemPath.createStandardFilter()`.
def _isSearchFilter( pathFilter ) :

	if not isinstance( pathFilter, Gaffer.MatchPatternPathFilter ) :
		return False

	with IECore.IgnoredExceptions( KeyError ) :
		return pathFilter.userData()["UI"]["editable"].value

	return False

## Returns the FileSequencePathFilters in `pathFilter`, which may be one
# itself, or a CompoundPathFilter holding them.
def _fileSequenceFilters( pathFilter ) :

	if isinstance( pathFilter, Gaffer.FileSequencePathFilter ) :
		return [ pathFilter ]
	elif isinstance( pathFilter, Gaffer.CompoundPathFilter ) :
		return [ f for f in pathFilter.getFilters() if isinstance( f, Gaffer.FileSequencePathFilter ) ]

	return []

## Shows the check boxes of a PathFilterWidget as switches, to match the
# grouping switches beside them.
def _showAsSwitches( widget ) :

	checkBoxes = widget._qtWidget().findChildren( QtWidgets.QCheckBox )
	if isinstance( widget._qtWidget(), QtWidgets.QCheckBox ) :
		checkBoxes.append( widget._qtWidget() )

	for checkBox in checkBoxes :
		checkBox.setProperty( "gafferDisplayMode", "Switch" )
		checkBox.style().unpolish( checkBox )
		checkBox.style().polish( checkBox )

# UDIM grouping
# =============

## Replaces the tiles of UDIM textures named `name_1001.ext` or `name.1001.ext`,
# with tile numbers from 1001 to 1999, with a single `name_<UDIM>.ext` or
# `name.<UDIM>.ext` path, which `FileSystemPath` treats as the whole set. When
# the path includes sequences, the tiles may also be listed as a `name.#.ext`
# file sequence, which is replaced too.
class _UDIMPathFilter( Gaffer.PathFilter ) :

	__tilePattern = re.compile( r"^(.*[._])(\d{4})(\.[A-Za-z0-9]+)$" )
	__sequencePattern = re.compile( r"^(.*[._])#+(\.[A-Za-z0-9]+)$" )

	def __init__( self ) :

		Gaffer.PathFilter.__init__( self )

	def _filter( self, paths, canceller ) :

		result = []
		udimPaths = {}

		for path in paths :

			IECore.Canceller.check( canceller )

			key = self.__udimKey( path )
			if key is None :
				result.append( path )
				continue

			if key not in udimPaths :
				udimPath = path.copy()
				udimPath[len( udimPath ) - 1] = key[0] + "<UDIM>" + key[1]
				udimPaths[key] = udimPath
				result.append( udimPath )

		return result

	## Returns `( prefix, suffix )` if the path is a UDIM tile or a sequence
	# of them, and `None` otherwise.
	def __udimKey( self, path ) :

		if not len( path ) :
			return None

		name = path[-1]

		match = self.__tilePattern.match( name )
		if match is not None :
			if 1001 <= int( match.group( 2 ) ) <= 1999 and path.isLeaf() :
				return ( match.group( 1 ), match.group( 3 ) )
			return None

		match = self.__sequencePattern.match( name )
		if match is not None :
			frameRange = path.property( "fileSystem:frameRange" )
			frames = [ int( f ) for f in re.findall( r"\d+", frameRange or "" ) ]
			if frames and min( frames ) >= 1001 and max( frames ) <= 1999 :
				return ( match.group( 1 ), match.group( 2 ) )

		return None

# Sequence grouping
# =================

## Replaces numbered frames, such as `name.0001.ext`, `name.0002.ext` and so
# on, with a single `name.####.ext` path for the sequence. Frame numbers must
# follow a `.` or `_` and come just before the extension, so that names such
# as `shot_v001.gfr` are left alone. Works whether or not the path includes
# sequences : the sequence paths always do, so they're valid and have the
# properties of their frames.
class _SequencePathFilter( Gaffer.PathFilter ) :

	__framePattern = re.compile( r"[._]-?\d+\.[A-Za-z0-9]+$" )
	__sequencePattern = re.compile( r"^.*[._]#+\.[A-Za-z0-9]+$" )

	def __init__( self ) :

		Gaffer.PathFilter.__init__( self )

	def _filter( self, paths, canceller ) :

		frames = {}
		for path in paths :
			IECore.Canceller.check( canceller )
			if len( path ) and self.__framePattern.search( path[-1] ) and path.isLeaf() :
				frames[path[-1]] = path

		if len( frames ) < 2 :
			return paths

		# Map each frame to its sequence.
		sequenceOfFrame = {}
		for sequence in IECore.findSequences( list( frames.keys() ), 2 ) :
			if self.__sequencePattern.match( sequence.fileName ) is None :
				continue
			for fileName in sequence.fileNames() :
				sequenceOfFrame[fileName] = sequence.fileName

		if not sequenceOfFrame :
			return paths

		existing = { path[-1] for path in paths if len( path ) }
		result = []
		added = set()
		for path in paths :
			name = path[-1] if len( path ) else None
			sequenceName = sequenceOfFrame.get( name )
			if sequenceName is None :
				result.append( path )
				continue
			# The path may already list the sequence, if it includes sequences.
			if sequenceName in added or sequenceName in existing :
				continue
			sequencePath = path.copy()
			sequencePath.setIncludeSequences( True )
			sequencePath[len( sequencePath ) - 1] = sequenceName
			added.add( sequenceName )
			result.append( sequencePath )

		return result

# Places
# ======
#
# A sidebar of places to jump to in the file system : bookmarks, recently
# used directories, the home directory and the drives (or the root directory
# on Linux and macOS).

class _PlacesWidget( GafferUI.Widget ) :

	__pathRole = QtCore.Qt.UserRole

	def __init__( self, placeChosenCallback, **kw ) :

		self.__tree = QtWidgets.QTreeWidget()
		self.__tree.setHeaderHidden( True )
		self.__tree.setRootIsDecorated( False )
		self.__tree.setIndentation( 12 )
		self.__tree.setUniformRowHeights( True )
		self.__tree.setSelectionMode( QtWidgets.QAbstractItemView.SingleSelection )
		self.__tree.setHorizontalScrollBarPolicy( QtCore.Qt.ScrollBarAlwaysOff )
		self.__tree.setContextMenuPolicy( QtCore.Qt.CustomContextMenu )

		GafferUI.Widget.__init__( self, self.__tree, **kw )

		self.__placeChosenCallback = placeChosenCallback
		self.__currentDirectory = None
		self.__bookmarks = None
		self.__forWidget = None
		self.__contextMenu = None

		self.__tree.itemClicked.connect( Gaffer.WeakMethod( self.__itemClicked ) )
		self.__tree.customContextMenuRequested.connect( Gaffer.WeakMethod( self.__contextMenuRequested ) )

	def update( self, bookmarks, forWidget ) :

		self.__bookmarks = bookmarks
		self.__forWidget = weakref.ref( forWidget )

		self.__tree.clear()

		locations = self.__locations()

		if bookmarks is not None :

			# Gaffer's startup files bookmark the home directory and the drives,
			# which are already listed under Locations, so they're left out here.
			# They're still in the bookmarks menu.
			locationDirectories = { self.__normalised( l[1] ) for l in locations }

			bookmarkItems = []
			for name in bookmarks.names() :
				directory = bookmarks.get( name, forWidget = forWidget )
				if not directory or self.__normalised( directory ) in locationDirectories :
					continue
				if not os.path.isdir( directory ) :
					continue
				bookmarkItems.append( ( name, directory, directory, name if name in bookmarks.names( persistent = True ) else None ) )
			self.__addSection( "Bookmarks", bookmarkItems )

			recentItems = []
			for directory in reversed( bookmarks.recents() ) :
				# The last two names, as "Teapot/Looks" says more than "Looks".
				name = "/".join( directory.rstrip( "/" ).split( "/" )[-2:] ) or directory
				recentItems.append( ( name, directory, directory, None ) )
			self.__addSection( "Recent", recentItems )

		self.__addSection( "Locations", locations )

		self.setCurrentDirectory( self.__currentDirectory )

	def setCurrentDirectory( self, directory ) :

		self.__currentDirectory = directory

		target = self.__normalised( directory )
		match = None
		for i in range( self.__tree.topLevelItemCount() ) :
			section = self.__tree.topLevelItem( i )
			for j in range( section.childCount() ) :
				item = section.child( j )
				if self.__normalised( item.data( 0, self.__pathRole ) ) == target :
					match = item
					break
			if match is not None :
				break

		self.__tree.blockSignals( True )
		try :
			if match is not None :
				self.__tree.setCurrentItem( match )
			else :
				self.__tree.clearSelection()
		finally :
			self.__tree.blockSignals( False )

	def __addSection( self, title, items ) :

		if not items :
			return

		section = QtWidgets.QTreeWidgetItem( self.__tree, [ title ] )
		section.setFlags( QtCore.Qt.ItemIsEnabled )
		font = section.font( 0 )
		font.setBold( True )
		section.setFont( 0, font )

		for label, directory, toolTip, bookmarkName in items :
			item = QtWidgets.QTreeWidgetItem( section, [ label ] )
			item.setData( 0, self.__pathRole, directory )
			item.setData( 0, self.__pathRole + 1, bookmarkName )
			item.setToolTip( 0, toolTip )

		section.setExpanded( True )

	@staticmethod
	def __normalised( directory ) :

		if not directory :
			return None

		directory = directory.replace( "\\", "/" )
		if len( directory ) > 1 :
			directory = directory.rstrip( "/" )
		if os.name == "nt" :
			directory = directory.lower()

		return directory

	@staticmethod
	def __locations() :

		home = pathlib.Path.home().as_posix()
		result = [ ( "Home", home, home, None ) ]

		if os.name != "nt" :
			result.append( ( "Root", "/", "/", None ) )
			return result

		for drive, label, free, total in _windowsDrives() :
			text = drive + ( "  " + label if label else "" )
			toolTip = drive + "/"
			if total :
				text += "  ({} free)".format( _formatSize( free ) )
				toolTip += "<br>{} free of {}".format( _formatSize( free ), _formatSize( total ) )
			result.append( ( text, drive + "/", toolTip, None ) )

		return result

	def __itemClicked( self, item, column ) :

		directory = item.data( 0, self.__pathRole )
		if directory :
			self.__placeChosenCallback( directory )

	def __contextMenuRequested( self, position ) :

		item = self.__tree.itemAt( position )
		if item is None or self.__bookmarks is None :
			return

		bookmarkName = item.data( 0, self.__pathRole + 1 )
		directory = item.data( 0, self.__pathRole )

		menuDefinition = IECore.MenuDefinition()
		if bookmarkName :
			menuDefinition.append( "/Remove Bookmark", { "command" : functools.partial( Gaffer.WeakMethod( self.__removeBookmark ), bookmarkName ) } )
		elif directory and item.parent() is not None and item.parent().text( 0 ) == "Recent" :
			menuDefinition.append( "/Remove From Recent", { "command" : functools.partial( Gaffer.WeakMethod( self.__removeRecent ), directory ) } )

		if not menuDefinition.size() :
			return

		self.__contextMenu = GafferUI.Menu( menuDefinition )
		self.__contextMenu.popup( parent = self )

	def __refresh( self ) :

		forWidget = self.__forWidget() if self.__forWidget is not None else None
		if forWidget is not None :
			self.update( self.__bookmarks, forWidget )

	def __removeBookmark( self, name ) :

		self.__bookmarks.remove( name )
		self.__refresh()

	def __removeRecent( self, directory ) :

		self.__bookmarks.removeRecent( directory )
		self.__refresh()

def _formatSize( size ) :

	for unit in ( "B", "KB", "MB", "GB" ) :
		if size < 1024 :
			return "{:.0f} {}".format( size, unit ) if unit == "B" else "{:.1f} {}".format( size, unit )
		size /= 1024.0

	return "{:.1f} TB".format( size )

# From `GetDriveTypeW()`, for drives without a volume label.
_driveTypeNames = { 2 : "Removable", 3 : "Local disk", 4 : "Network", 5 : "CD/DVD" }

## Returns `( drive, label, freeBytes, totalBytes )` for each drive on Windows.
# Network drives get no label or sizes, because asking a disconnected one
# for them can block for a long time.
def _windowsDrives() :

	import ctypes

	kernel32 = ctypes.windll.kernel32
	driveRemote, driveCDROM = 4, 5

	result = []
	mask = kernel32.GetLogicalDrives()
	for i in range( 26 ) :

		if not mask & ( 1 << i ) :
			continue

		drive = chr( ord( "A" ) + i ) + ":"
		driveType = kernel32.GetDriveTypeW( drive + "\\" )

		label, free, total = "", 0, 0
		if driveType not in ( driveRemote, driveCDROM ) :
			buffer = ctypes.create_unicode_buffer( 261 )
			if kernel32.GetVolumeInformationW( drive + "\\", buffer, len( buffer ), None, None, None, None, 0 ) :
				label = buffer.value
			freeBytes, totalBytes = ctypes.c_ulonglong(), ctypes.c_ulonglong()
			if kernel32.GetDiskFreeSpaceExW( drive + "\\", ctypes.byref( freeBytes ), ctypes.byref( totalBytes ), None ) :
				free, total = freeBytes.value, totalBytes.value

		result.append( ( drive, label or _driveTypeNames.get( driveType, "" ), free, total ) )

	return result
